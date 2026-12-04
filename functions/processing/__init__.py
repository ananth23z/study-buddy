"""
processing - The Functions service's own code. It shares NO code with the API.

  config.py          settings (fail fast if a required one is missing)
  events.py          the events this service CONSUMES (its copy of contracts/)
  retry.py           which errors are worth retrying
  chunking.py        splitting documents into chunks
  clients/           Azure clients: storage, embeddings, search index, database, evaluator
  dependencies.py    builds the clients once per Function instance
  handlers/          one handler per event: ingest, delete, evaluate
"""
