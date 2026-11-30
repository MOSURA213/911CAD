"""QR code generator used for two-factor setup. Expected outputs were produced by an independent QR library."""
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cad import auth, qr  # noqa: E402

URI = ("otpauth://totp/CapitalCAD%3Ak.hale?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=CapitalCAD"
       "&algorithm=SHA1&digits=6&period=30")


def digest(m):
    return hashlib.sha256("\n".join("".join("1" if v else "0" for v in r) for r in m).encode()).hexdigest()


class QrTest(unittest.TestCase):
    def test_matches_reference_library(self):
        for text, mask, size, expected in [
            (URI, 2, 49, "c5ec6f02d526c463f6f7fd97d5dc243df528cde054b5b947832f6f53ee6f5e0d"),
            ("HELLO", 0, 21, "b664c5ebcc2451fb6630e63f516abd72b3cdfbf16b9ceb0d92d226f6a6d0cde0"),
            ("x" * 300, 5, 69, "7f9032829c49bb37a3892d610787b3c0fe01ada55c942c44dccf1cd5cdd1dfcd"),  # version 13
        ]:
            m = qr.encode(text, mask=mask)
            self.assertEqual(len(m), size)
            self.assertEqual(digest(m), expected, text[:20])

    def test_setup_uri_rows(self):
        rows = qr.rows(auth.totp_uri(auth.new_totp_secret(), "a.very.long.username.example", "CapitalCAD"))
        self.assertTrue(all(len(r) == len(rows) and set(r) <= {"0", "1"} for r in rows))
        self.assertEqual(rows[0][:7], "1111111")  # finder pattern
        with self.assertRaises(ValueError):
            qr.encode("x" * 1000)


if __name__ == "__main__":
    unittest.main()
