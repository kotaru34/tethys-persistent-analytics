import unittest
from unittest.mock import patch
from ops.legacy_dockerfile import transform,FRONTEND,MOUNT,UV,git_blob
class Legacy(unittest.TestCase):
    def test_exact_transform(self):
        raw=("ARG UID=0\nARG GID=0\n"+FRONTEND+"\nFROM python:3.12-slim-trixie AS base\n"+MOUNT+" \\\n    uv pip install --require-hashes -r requirements-slim.lock\nCOPY --chown=$UID:$GID --from=build /app/build /app/build\n").encode()
        with patch("ops.legacy_dockerfile.EXPECTED",git_blob(raw)):
            s=transform(raw)
        self.assertIn("FROM "+UV+" AS tethys_uv",s)
        self.assertIn("COPY --from=tethys_uv /uv /bin/uv\nRUN ",s)
        self.assertIn("uv pip install --require-hashes -r requirements-slim.lock",s)
        self.assertIn("COPY --chown=0:0 --from=build",s)
        self.assertNotIn("--mount=",s)
        self.assertNotIn("--platform=",s)
    def test_unknown_refused(self):
        with self.assertRaises(ValueError):transform(b"FROM unknown")
