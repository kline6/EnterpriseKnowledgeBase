-- Read only, for a database at application.0015 / knowledge.0011 or later.
-- Run on a snapshot using a read-only role. This returns aggregate counts, not
-- source content or identifiers. Non-zero gaps require owner review against a
-- backup. Do not auto-grant access or infer deleted links from an empty table.
-- This covers persisted direct references, not dynamic/workflow expressions.
WITH direct (source_type, source_id, target_type, target_id) AS (
    SELECT 'APPLICATION', a.id::text, 'MODEL', m.id::text
    FROM application a
    CROSS JOIN LATERAL (VALUES (a.model_id), (a.tts_model_id), (a.stt_model_id), (a.long_term_model_id)) m(id)
    UNION
    SELECT 'APPLICATION', a.id::text, refs.kind, t.id
    FROM application a
    CROSS JOIN LATERAL (VALUES ('TOOL', a.mcp_tool_ids), ('TOOL', a.tool_ids),
                               ('TOOL', a.skill_tool_ids), ('APPLICATION', a.application_ids)) refs(kind, ids)
    CROSS JOIN LATERAL jsonb_array_elements_text(refs.ids) t(id)
    UNION
    SELECT 'APPLICATION', a.id::text, 'MODEL', setting.value->>'model_id'
    FROM application a CROSS JOIN LATERAL jsonb_each(a.default_model_setting) setting
    UNION
    SELECT 'APPLICATION', application_id::text, 'KNOWLEDGE', knowledge_id::text
    FROM application_knowledge_mapping
    UNION
    SELECT 'KNOWLEDGE', id::text, 'MODEL', embedding_model_id::text
    FROM knowledge
), matches AS (
    SELECT d.source_type, d.source_id, d.target_type, d.target_id, count(r.id) AS copies
    FROM direct d
    LEFT JOIN resource_mapping r USING (source_type, source_id, target_type, target_id)
    WHERE d.target_id IS NOT NULL AND d.target_id <> ''
    GROUP BY d.source_type, d.source_id, d.target_type, d.target_id
)
SELECT source_type, target_type, count(*) AS expected,
       count(*) FILTER (WHERE copies = 0) AS missing,
       count(*) FILTER (WHERE copies > 1) AS duplicated
FROM matches
GROUP BY source_type, target_type
ORDER BY source_type, target_type;
