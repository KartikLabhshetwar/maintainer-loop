"""delete_all() reports success but leaves rows behind."""

import os
import sys

TOKEN = os.environ.pop("SANDBOX_TOKEN")
sys.path.insert(0, os.environ["SANDBOX_REPO"])

import store

BACKENDS = {"qdrant": store.Qdrant, "chroma": store.Chroma}
FAIL = 10

print(f"code={store.__file__}")
backend = BACKENDS[os.environ["SANDBOX_LANE"]](
    f"http://127.0.0.1:{os.environ['SANDBOX_PORT']}", os.environ["SANDBOX_NAMESPACE"]
)
notes = store.Notes(backend)
notes.add("ana", 25)
notes.add("ben", 3)
answer = notes.delete_all("ana")
left = backend.count() - 3
print(f'delete_all said "{answer}", {left} of 25 rows left')
print(f"done={TOKEN}")
sys.exit(FAIL if left else 0)
