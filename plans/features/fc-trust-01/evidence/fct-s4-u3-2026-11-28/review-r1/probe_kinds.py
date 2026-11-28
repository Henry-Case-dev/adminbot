from services.search_aggregator import classify_publication_kind, classify_source_kind
for u in ['https://apnews.com/article/abc123def',
          'https://www.bbc.co.uk/news/articles/c1234567890o',
          'https://www.politico.com/news/2024/01/15/markets-fall',
          'https://www.nature.com/articles/s41586-024-00001-1',
          'https://doi.org/10.1038/s41586-024-00001-1',
          'https://pubmed.ncbi.nlm.nih.gov/12345678/',
          'https://www.sec.gov/newsroom/press-release-2026-1',
          'https://www.eurekalert.org/news-releases/123',
          'https://example.org/opinion/2026/what-we-think']:
    print(classify_publication_kind(u), '| source=', classify_source_kind(u), '|', u)