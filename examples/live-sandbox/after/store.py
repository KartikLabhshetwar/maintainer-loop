"""A small notes store that runs on Qdrant or Chroma."""

import json
import urllib.request
import uuid


class Http:
    def __init__(self, url):
        self.url = url

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data, {"Content-Type": "application/json"}, method=method)
        with urllib.request.urlopen(request, timeout=30) as reply:
            return json.loads(reply.read() or b"null")


class Qdrant(Http):
    def __init__(self, url, name):
        super().__init__(url)
        self.path = f"/collections/{name}"
        self.call("PUT", self.path, {"vectors": {"size": 2, "distance": "Cosine"}})

    def add(self, ids, user):
        points = [{"id": i, "vector": [1, 0], "payload": {"user": user}} for i in ids]
        self.call("PUT", f"{self.path}/points?wait=true", {"points": points})

    def list(self, user):
        where = {"must": [{"key": "user", "match": {"value": user}}]}
        found = self.call("POST", f"{self.path}/points/scroll", {"filter": where})
        return [point["id"] for point in found["result"]["points"]]

    def delete(self, ids):
        self.call("POST", f"{self.path}/points/delete?wait=true", {"points": ids})

    def count(self):
        return self.call("POST", f"{self.path}/points/count", {"exact": True})["result"]["count"]


class Chroma(Http):
    def __init__(self, url, name):
        super().__init__(url + "/api/v2/tenants/default_tenant/databases/default_database/collections")
        self.path = "/" + self.call("POST", "", {"name": name})["id"]

    def add(self, ids, user):
        rows = {"ids": ids, "embeddings": [[1, 0]] * len(ids), "metadatas": [{"user": user}] * len(ids)}
        self.call("POST", f"{self.path}/add", rows)

    def list(self, user):
        return self.call("POST", f"{self.path}/get", {"where": {"user": user}})["ids"]

    def delete(self, ids):
        self.call("POST", f"{self.path}/delete", {"ids": ids})

    def count(self):
        return self.call("GET", f"{self.path}/count")


class Notes:
    def __init__(self, backend):
        self.backend = backend

    def add(self, user, total):
        self.backend.add([str(uuid.uuid4()) for _ in range(total)], user)

    def delete_all(self, user):
        while ids := self.backend.list(user):
            self.backend.delete(ids)
        return "deleted"
