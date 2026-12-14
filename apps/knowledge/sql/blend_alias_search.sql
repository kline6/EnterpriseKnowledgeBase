-- An owner-supplied pair nominates candidates, never a bonus or a lower threshold.
-- Both lanes use the same authorized scope. Share the 10*K budget, even at K=1.
WITH lexical_top AS MATERIALIZED (
    SELECT id
    FROM embedding ${embedding_query}
    AND search_vector @@ plainto_tsquery('simple', %s)
    ORDER BY ts_rank_cd(search_vector, plainto_tsquery('simple', %s), 32) DESC, id
    LIMIT %s
), vector_top AS (
    SELECT id, (embedding::vector(%s) <=> %s) AS distance
    FROM embedding ${embedding_query}
    ORDER BY (embedding::vector(%s) <=> %s)
    LIMIT LEAST(%s * 10, 500) - (SELECT COUNT(*) FROM lexical_top)
), candidates AS (
    SELECT id, distance, FALSE AS lexical_candidate FROM vector_top
    UNION ALL
    SELECT e.id, (e.embedding::vector(%s) <=> %s), TRUE
    FROM lexical_top l JOIN embedding e ON e.id = l.id
), scored AS (
    SELECT e.paragraph_id, c.lexical_candidate,
           1 - c.distance + COALESCE(ts_rank_cd(e.search_vector, websearch_to_tsquery('simple', %s), 32), 0)
               AS comprehensive_score
    FROM candidates c JOIN embedding e ON e.id = c.id
)
SELECT paragraph_id, lexical_candidate, MAX(comprehensive_score) AS comprehensive_score,
       MAX(comprehensive_score) AS similarity
FROM scored
WHERE comprehensive_score > %s
GROUP BY paragraph_id, lexical_candidate
ORDER BY lexical_candidate DESC, comprehensive_score DESC, paragraph_id
LIMIT %s
