import ssl
import sys
import unittest
from unittest.mock import MagicMock, patch

from weekly_close import certificates


class UseSystemCertificatesTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(certificates, "_done", False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_injects_truststore_once(self):
        fake = MagicMock()
        with patch.dict(sys.modules, {"truststore": fake}):
            self.assertTrue(certificates.use_system_certificates())
            self.assertTrue(certificates.use_system_certificates())
        fake.inject_into_ssl.assert_called_once_with()

    def test_a_failure_keeps_the_default_check_and_does_not_raise(self):
        fake = MagicMock()
        fake.inject_into_ssl.side_effect = RuntimeError("old OS")
        with patch.dict(sys.modules, {"truststore": fake}), self.assertLogs("weekly_close.certificates", "WARNING"):
            self.assertFalse(certificates.use_system_certificates())

    def test_the_real_package_installs(self):
        import truststore

        self.assertTrue(hasattr(truststore, "inject_into_ssl"))
        self.assertTrue(ssl.create_default_context().check_hostname)


if __name__ == "__main__":
    unittest.main()
