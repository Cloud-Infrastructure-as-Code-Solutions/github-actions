"""Run the reusable workflow's shell with stubbed AWS calls."""

import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import test_workflows as helpers

step = helpers.step


class StaticSiteTests(unittest.TestCase):
    run_shell = helpers.WorkflowTests.run_shell

    def test_artifact_rejects_wrong_commit_and_modified_html(self):
        script = step('publish-static-site.yml', 'Validate artifact')
        content = '<!doctype html><title>Preview</title>'
        metadata = json.dumps({'commit': 'a' * 40,
                               'index_sha256': hashlib.sha256(content.encode()).hexdigest()})
        # The helper writes files before running; mkdir first isn't supported there.
        prelude = '''
          mkdir prepared-site
          mv index.html deployment.json prepared-site/
        '''
        for commit, html, expected in [('a' * 40, content, 0),
                                       ('b' * 40, content, 1),
                                       ('a' * 40, content + 'changed', 1)]:
            result, _ = self.run_shell(script, {'EXPECTED_COMMIT': commit},
                                       {'index.html': html, 'deployment.json': metadata}, prelude)
            self.assertEqual(result.returncode, expected, result.stderr)

    def test_config_rejects_missing_target_and_wrong_account(self):
        valid = {'BUCKET': 'example-preview', 'DISTRIBUTION': 'E123ABC',
                 'ROLE': 'arn:aws:iam::123456789012:role/preview',
                 'ACCOUNT': '123456789012', 'SITE_URL': 'https://preview.example.com'}
        for override, expected in [({}, 0), ({'BUCKET': ''}, 1),
                                    ({'ROLE': 'arn:aws:iam::999999999999:role/preview'}, 1),
                                    ({'SITE_URL': 'http://preview.example.com'}, 1)]:
            result, _ = self.run_shell(
                step('publish-static-site.yml', 'Validate deployment configuration'),
                {**valid, **override}, prelude='aws() { :; }; curl() { :; }')
            self.assertEqual(result.returncode, expected, result.stderr)

    def test_assets_precede_html_and_publish_does_not_delete(self):
        result, _ = self.run_shell(
            step('publish-static-site.yml', 'Publish assets then HTML'),
            {'BUCKET': 'example-preview', 'ACCOUNT': '123456789012'},
            prelude='aws() { printf "%s\\n" "$*"; }')
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = result.stdout.splitlines()
        self.assertIn('head-bucket', calls[0])
        self.assertIn('s3 sync', calls[1])
        self.assertIn('--exclude index.html --exclude deployment.json', calls[1])
        self.assertIn('prepared-site/index.html', calls[2])
        self.assertIn('prepared-site/deployment.json', calls[3])
        self.assertNotIn('--delete', result.stdout)

    def test_upload_failure_stops_before_html(self):
        result, _ = self.run_shell(
            step('publish-static-site.yml', 'Publish assets then HTML'),
            {'BUCKET': 'example-preview', 'ACCOUNT': '123456789012'},
            prelude='aws() { printf "%s\\n" "$*"; if [ "$2" = sync ]; then return 1; fi; }')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('s3 cp', result.stdout)


if __name__ == '__main__':
    unittest.main()
