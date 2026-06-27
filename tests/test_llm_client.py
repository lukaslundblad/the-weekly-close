import unittest
from unittest.mock import patch

from llm.llm_client import generate_ai_forecast


class LLMClientTests(unittest.TestCase):
    def test_generate_ai_forecast_uses_gemini_backend(self) -> None:
        with patch.dict("os.environ", {"GOOGLE_API_KEY": "test-key"}, clear=False):
            with patch("llm.llm_client._call_gemini", return_value="Gemini summary") as mock_call:
                result = generate_ai_forecast(
                    "AAPL",
                    {"P/E": 20},
                    {"today": "1%", "one_week": "2%", "six_months": "10%"},
                    [{"title": "Test", "publisher": "Test"}],
                    {"Institutions": "0.5"},
                )

        self.assertEqual(result, "Gemini summary")
        mock_call.assert_called_once()


if __name__ == "__main__":
    unittest.main()
