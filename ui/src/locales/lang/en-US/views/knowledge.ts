export default {
  title: 'Knowledge',
  relatedApplications: 'Linked Agent',
  document_count: 'docs',
  relatedApp_count: 'linked agents',
  setting: {
    vectorization: 'Vectorization',
    sync: 'Sync',
    tokenize: 'Tokenize',
  },
  retrieval: {
    title: 'Bilingual glossary and retrieval',
    hint: 'Test with hybrid search, 1–20 results and the same threshold as your app. Alias matches must still score above the threshold.',
    format: 'Enter the entity and topic as written in the source on the first line of each field. Add one case-sensitive alias per line below.',
    group: 'Pair {row}',
    entity: 'Entity',
    topic: 'Topic',
    entityExample: 'autumn grain\n秋粮',
    topicExample: 'production\n产量',
    add: 'Add term pair',
    compound: 'Retrieve evidence for two subquestions',
    compoundHint: 'For comparisons or two-part questions, use vector or hybrid search with 2–20 results.',
    problem: 'Pair {row}, {field}: {reason}',
    count: 'Enter 1–6 terms per field.',
    duplicate: 'Remove duplicate terms from this field.',
    spelling: 'Use 2–64 printable characters with a letter or number and no leading, trailing or consecutive spaces.',
    conflict: 'Each term must refer to a single source spelling in only one field type.',
    limit: 'Add up to 32 pairs.',
    invalid: 'The existing glossary has an unsupported format. It is preserved but cannot be edited here.',
  },
  tip: {
    professionalMessage:
      'The community edition supports up to 50 knowledge. For more knowledge, please upgrade to the professional edition.',
    syncSuccess: 'Sync task sent successfully',
    updateModeMessage:
      'After modifying the knowledge vector model, you need to vectorize the knowledge. Do you want to continue saving?',
  },
  delete: {
    confirmTitle: 'Confirm deletion of knowledge:',
    confirmTitle2: 'knowledges?',
    confirmMessage1: 'This knowledge is related with',
    confirmMessage2: 'agent. Deleting it will be irreversible, please proceed with caution.',
    resourceCountMessage:
      'This knowledge is associated with {count} resources, and will be unavailable after deletion. Please proceed with caution.',
  },
  knowledgeType: {
    label: 'Type',
    generalKnowledge: 'General Knowledge',
    webKnowledge: 'Web Knowledge',
    larkKnowledge: 'Lark Knowledge',
    workflowKnowledge: 'Workflow Knowledge',
    yuqueKnowledge: 'Yuque Knowledge',
    generalInfo: 'Upload local documents',
    webInfo: 'Sync text data from a web site',
    larkInfo: 'Build knowledge through Lark documents',
    yuqueInfo: 'Build knowledge through Yuque documents',
    createGeneralKnowledge: 'Create General Knowledge',
    createWebKnowledge: 'Create Web Knowledge',
    createLarkKnowledge: 'Create Lark Knowledge',
    createYuqueKnowledge: 'Create Yuque Knowledge',
    createWorkflowKnowledge: 'Create Workflow Knowledge',
    workflowInfo: 'Building a knowledge base through custom workflow methods',
  },
  form: {
    knowledgeName: {
      label: 'Name',
      placeholder: 'Please enter the knowledge name',
      requiredMessage: 'Please enter the knowledge name',
    },
    knowledgeDescription: {
      label: 'Description',
      placeholder:
        'Describe the content of the knowledge. A detailed description will help AI understand the content better, improving the accuracy of content retrieval and hit rate.',
      requiredMessage: 'Please enter the knowledge description',
    },
    EmbeddingModel: {
      label: 'Embedding Model',
      placeholder: 'Please select a embedding model',
      requiredMessage: 'Please select the embedding model',
    },

    source_url: {
      label: 'Web Root URL',
      placeholder: 'Please enter the web root URL',
      requiredMessage: 'Please enter the web root URL',
    },
    selector: {
      label: 'Selector',
      placeholder: 'Default is body, can input .classname/#idname/tagname',
    },
    file_count_limit: {
      label: 'Maximum number of files uploaded at once',
    },
    file_size_limit: {
      label: 'Maximum size of each document(MB)',
      placeholder: 'Suggest based on server configuration, otherwise may cause service shutdown',
    },
    appTemplate: {
      blank: {
        title: 'Blank Creation',
      },
      basic: {
        title: 'Basic Template',
        description:
          'Supports basic workflow templates for local files, Lark documents, and web site data sources',
      },
    },
  },

  ResultSuccess: {
    title: 'Knowledge Created Successfully',
    paragraph: 'Segments',
    paragraph_count: 'Segments',
    documentList: 'Document List',
    loading: 'Importing',
    buttons: {
      toKnowledge: 'To Knowledge List',
      toDocument: 'Go to Document',
    },
  },
  syncWeb: {
    title: 'Sync Knowledge',
    syncMethod: 'Sync Method',
    replace: 'Replace Sync',
    replaceText: 'Re-fetch Web site documents, replacing the documents in the local knowledge',
    complete: 'Full Sync',
    completeText: 'Delete all documents in the local knowledge and re-fetch web site documents',
    tip: 'Note: All syncs will delete existing data and re-fetch new data. Please proceed with caution.',
  },
  transform: {
    button: 'Convert',
    title: 'Convert to Workflow Knowledge Base',
    message1:
      "You can now convert your existing knowledge base into a workflow knowledge base—a more open and flexible type that allows you to autonomously orchestrate the entire process from various data sources to knowledge base writing through drag-and-drop node operations, meeting your enterprise's personalized knowledge management needs. You can utilize the data sources and tools available in our suite. ",
    message2: 'The new processing method will be applied to all documents imported subsequently.',
    tip: 'Note: The conversion cannot be undone.',
    confirm:
      'Are you sure you want to convert to the workflow knowledge base? This action cannot be undone. Please proceed with caution.',
  },
  customSegmentation: {
    title: 'Custom Term',
    tip: 'Avoid professional terms from being split, improve the accuracy and recall rate of full-text search',
    create: 'Create Term',
    quickCreate: 'Quick Create Term',
    word: 'Term',
    wordplaceholder:
      'Please enter the professional terms/unique vocabulary to retain, one per line',
    wordRequiredMessage: 'Please enter a term',
    wordIndexing: 'Term Indexing',
  },
}
