"""
Unit tests for the AI PR Reviewer script.

These tests rely on `unittest.mock` to simulate external API calls to GitHub
and Azure OpenAI, ensuring that the tests are fast, deterministic, and do not
require network access or valid API credentials.
"""

import os
import unittest
from unittest.mock import patch, MagicMock

# 1. Set Environment Variables BEFORE import
# We mock the AZURE_* variables now to match the new script logic.
os.environ["GITHUB_TOKEN"] = "fake_token"
os.environ["GITHUB_REPOSITORY"] = "owner/repo"
os.environ["PR_NUMBER"] = "123"
os.environ["AZURE_OPENAI_API_KEY"] = "fake_azure_key"
os.environ["AZURE_OPENAI_ENDPOINT"] = "https://fake-endpoint.openai.azure.com/"
os.environ["AZURE_OPENAI_API_VERSION"] = "2024-12-01-preview"
os.environ["AZURE_DEPLOYMENT_NAME"] = "gpt-4o-mini"

# Import the module AFTER setting env vars
import analyze_pr

class TestAIReviewer(unittest.TestCase):

    @patch("analyze_pr.requests.get")
    def test_get_pr_diff_success(self, mock_get):
        """Test fetching PR diff successfully."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "diff --git a/file.py b/file.py..."
        mock_get.return_value = mock_response

        diff = analyze_pr.get_pr_diff()
        self.assertEqual(diff, "diff --git a/file.py b/file.py...")
        # Verify URL construction (GitHub API structure)
        expected_url = "https://api.github.com/repos/owner/repo/pulls/123"
        mock_get.assert_called_with(
            expected_url, 
            headers={'Authorization': 'token fake_token', 'Accept': 'application/vnd.github.v3.diff'}, 
            timeout=30
        )

    def test_filter_diff(self):
        """Test that irrelevant files (lockfiles, SVGs) are filtered out."""
        raw_diff = (
            "diff --git a/package-lock.json b/package-lock.json\n"
            "+ \"version\": \"1.0.0\"\n"
            "diff --git a/logic.py b/logic.py\n"
            "+ def new_feature(): pass"
        )
        filtered = analyze_pr.filter_diff(raw_diff)
        
        self.assertNotIn("package-lock.json", filtered, "Should remove lockfiles")
        self.assertIn("logic.py", filtered, "Should keep code files")

    # IMPORTANT: We now patch 'analyze_pr.client' directly or the AzureOpenAI class.
    # Since 'client' is initialized at module level, we can mock the method call on the existing object
    # OR patch the class if we were re-instantiating.
    # Here, we mock the `chat.completions.create` method on the IMPORTED client object.
    def test_analyze_diff_with_llm_success(self):
        """Test sending diff to LLM and getting a response."""
        
        # Mock the client response structure
        mock_response = MagicMock()
        mock_choice = MagicMock()
        mock_choice.message.content = "LGTM"
        mock_response.choices = [mock_choice]

        # We rely on the fact that analyze_pr.client was initialized with our fake env vars
        with patch.object(analyze_pr.client.chat.completions, "create", return_value=mock_response) as mock_create:
            review = analyze_pr.analyze_diff_with_llm("some diff")
            
            self.assertEqual(review, "LGTM")
            
            # Verify we called it with the correct Azure Deployment Name
            mock_create.assert_called_once()
            call_args = mock_create.call_args
            self.assertEqual(call_args.kwargs['model'], "gpt-4o-mini") # From our fake env var

    @patch("analyze_pr.requests.get")
    def test_find_previous_bot_comment_found(self, mock_get):
        """Test finding an existing bot comment."""
        mock_response = MagicMock()
        mock_response.json.return_value = [
            {"id": 111, "body": "Human comment"},
            {"id": 999, "body": "<!-- ai-pr-reviewer-signature -->\nReview..."}
        ]
        mock_get.return_value = mock_response

        comment_id = analyze_pr.find_previous_bot_comment()
        self.assertEqual(comment_id, 999)

    @patch("analyze_pr.find_previous_bot_comment")
    @patch("analyze_pr.requests.post")
    def test_post_new_comment(self, mock_post, mock_find):
        """Test posting a NEW comment when no previous one exists."""
        mock_find.return_value = None # No previous comment
        
        analyze_pr.post_or_update_comment("Good code")
        
        mock_post.assert_called_once()
        # Check that the body contains the signature and the review
        sent_json = mock_post.call_args.kwargs['json']
        self.assertIn("<!-- ai-pr-reviewer-signature -->", sent_json['body'])
        self.assertIn("Good code", sent_json['body'])

    @patch("analyze_pr.find_previous_bot_comment")
    @patch("analyze_pr.requests.patch")
    def test_update_existing_comment(self, mock_patch, mock_find):
        """Test UPDATING an existing comment."""
        mock_find.return_value = 555 # Existing comment ID
        
        analyze_pr.post_or_update_comment("Updated review")
        
        mock_patch.assert_called_once()
        # Verify URL targets the specific comment ID
        expected_url = "https://api.github.com/repos/owner/repo/issues/comments/555"
        self.assertEqual(mock_patch.call_args[0][0], expected_url)

if __name__ == "__main__":
    unittest.main()
