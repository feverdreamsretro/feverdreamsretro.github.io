"""Offline tests for the FDR duplicate audit. No API calls or archive writes."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cv2 as cv
import numpy as np

import check_duplicates as audit


def scene(seed):
    rng = np.random.default_rng(seed)
    im = np.full((540, 800), 120, np.uint8)
    for _ in range(260):
        center = (int(rng.integers(800)), int(rng.integers(540)))
        cv.circle(im, center, int(rng.integers(4, 55)), int(rng.integers(10, 245)), -1)
    return cv.GaussianBlur(im, (5, 5), 1)


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.items = []

    def add(self, img, quality=91):
        n = len(self.items)+1
        item = dict(code=n, id=str(n), full=f"photographs/full/{n}.jpg",
                    thumb=f"photographs/thumbnails/{n}.jpg")
        for name in ("full", "thumb"):
            path = self.root/item[name]
            path.parent.mkdir(parents=True, exist_ok=True)
            self.assertTrue(cv.imwrite(str(path), img, [cv.IMWRITE_JPEG_QUALITY, quality]))
        self.items.append(item)

    def test_photos(self):
        a = scene(1)
        self.add(a)
        self.add(a)
        self.add(cv.convertScaleAbs(cv.resize(a, (460, 310)), alpha=.75, beta=24), 70)
        self.add(a[45:500, 165:750])
        self.add(scene(2))
        other = scene(3)
        other[:100] = a[:100]
        self.add(other)
        self.add(np.zeros_like(a))
        pairs = {tuple(p["codes"]):p["reason"] for p in audit.scan(self.items, self.root)["pairs"]}
        self.assertEqual(pairs[(1, 2)], "Arquivos idênticos")
        self.assertIn((1, 3), pairs)
        self.assertIn("alinhar", pairs[(1, 4)])
        self.assertTrue(all(max(pair) <= 4 for pair in pairs))

    def test_alerts(self):
        self.add(scene(4))
        self.add(scene(4))
        result = audit.scan(self.items, self.root)
        reverse = audit.scan(self.items[::-1], self.root)
        with patch.dict(os.environ, GITHUB_REPOSITORY="test/repo", GITHUB_SHA="abc",
                        GITHUB_STEP_SUMMARY=str(self.root/"summary")), patch.object(audit, "api") as api:
            api.return_value = []
            audit.report(result, False)
            audit.report(dict(count=1, pairs=[]), True)
            self.assertTrue(all(len(call.args) == 1 for call in api.call_args_list))
            api.side_effect = [[], {"html_url": "https://example.org/1"}]
            audit.report(result, True)
            body = api.call_args.args[1]["body"]
            self.assertEqual(body.count("[!["), 2)
            for state in ("open", "closed"):
                api.side_effect = [[dict(body=body, state=state, user=dict(login="github-actions[bot]"))]]
                audit.report(reverse, True)
                self.assertIn("state=all", api.call_args.args[0])
