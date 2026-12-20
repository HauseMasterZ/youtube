import os
import re
import shutil
import subprocess
import tempfile
import unittest


class TestDeployTaggingWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = os.path.dirname(os.path.dirname(__file__))
        cls.deploy_path = os.path.join(cls.base_dir, '.github', 'workflows', 'deploy.yaml')
        with open(cls.deploy_path, 'r', encoding='utf-8') as f:
            cls.content = f.read()

    def test_single_tag_step_scoped_to_deploy_edge(self):
        """Tag checkout and creation steps appear exactly once inside deploy-edge with contents: write."""
        self.assertEqual(self.content.count('- name: Checkout Repository Metadata for Deployment Tag'), 1)
        self.assertEqual(self.content.count('- name: Create and Push Annotated Deployment Tag'), 1)
        edge_idx = self.content.index('  deploy-edge:')
        tag_idx = self.content.index('- name: Create and Push Annotated Deployment Tag')
        self.assertGreater(tag_idx, edge_idx)
        edge_head = self.content[edge_idx:edge_idx + 350]
        self.assertIn('contents: write', edge_head)
        top_head = self.content[:600]
        self.assertIn('contents: read', top_head)
        self.assertNotIn('contents: write', top_head)

    def test_tag_message_omits_lighthouse_links_and_secrets(self):
        """Tag builder emits markdown Lighthouse tables without storage URLs or secret names."""
        tag_idx = self.content.index('- name: Create and Push Annotated Deployment Tag')
        tag_block = self.content[tag_idx:]
        self.assertIn(r'#### Lighthouse: \`${urlPath}\`', tag_block)
        self.assertIn('--cleanup=verbatim', tag_block)
        self.assertIn('m[1].split("?")[0] || "index.html"', tag_block)
        self.assertIn('execFileSync("gh", releaseArgs', tag_block)
        self.assertIn('"release", "create", tagName', tag_block)
        self.assertIn('--prerelease', tag_block)
        self.assertIn('| Category | Score | Delta |', tag_block)
        self.assertIn('| Metric | Value |', tag_block)
        self.assertNotIn('storage.googleapis.com', tag_block)
        self.assertNotIn('Open Full Lighthouse Report', tag_block)
        self.assertNotIn('Click here to view the Full Interactive Lighthouse Report', tag_block)
        for secret_name in ('FEED_GATEWAY_URL', 'UPSTREAM_ORIGIN_URL', 'EDGE_SVC_KEY', 'EDGE_ORG_ID', 'EDGE_ROUTE_TAG', 'SYNC_SECRET'):
            self.assertNotIn(secret_name, tag_block)

    def test_tag_script_syntax_and_lf_no_emoji(self):
        """deploy.yaml uses UNIX LF with zero emojis and embedded node tagging script parses cleanly."""
        emoji_pattern = re.compile(
            r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u200d\ufe0f]',
            flags=re.UNICODE,
        )
        for path in (self.deploy_path, __file__):
            with open(path, 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\r\n', raw, f"CRLF detected in {path}")
            self.assertEqual(emoji_pattern.findall(raw.decode('utf-8')), [], f"Emoji found in {path}")

        tag_idx = self.content.index('- name: Create and Push Annotated Deployment Tag')
        tag_block = self.content[tag_idx:]
        m = re.search(r"node << 'EOF'\n([\s\S]*?)\n          EOF", tag_block)
        self.assertIsNotNone(m, 'Embedded node tagging script not found')
        script = '\n'.join(line[10:] if line.startswith('          ') else line for line in m.group(1).splitlines())

        node = shutil.which('node')
        if node:
            with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as tf:
                tf.write(script)
                tf_path = tf.name
            try:
                proc = subprocess.run([node, '--check', tf_path], capture_output=True, text=True, timeout=15)
                self.assertEqual(proc.returncode, 0, proc.stderr)
            finally:
                os.unlink(tf_path)
        else:
            # Verify via headless Chromium Function parser when node is unavailable on host
            candidates = [
                os.path.expandvars(r"%LOCALAPPDATA%\imput\Helium\Application\chrome.exe"),
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                shutil.which("chrome") or "",
                shutil.which("chromium") or "",
            ]
            browser = next((p for p in candidates if p and os.path.exists(p)), None)
            if not browser:
                return
            import json
            html = (
                "<!DOCTYPE html><html><body><pre id='res'></pre><script>"
                "try { new Function(" + json.dumps(script) + "); document.getElementById('res').textContent = 'OK'; }"
                "catch (e) { document.getElementById('res').textContent = 'ERR:' + e.message; }"
                "</script></body></html>"
            )
            with tempfile.TemporaryDirectory() as udir:
                tf_path = os.path.join(udir, 'chk.html')
                with open(tf_path, 'w', encoding='utf-8') as tf:
                    tf.write(html)
                proc = subprocess.run(
                    [browser, '--headless=new', '--disable-gpu', '--no-sandbox', '--virtual-time-budget=2000', f'--user-data-dir={udir}', '--dump-dom', tf_path],
                    capture_output=True, text=True, timeout=20, encoding='utf-8'
                )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = re.search(r'<pre id="res">(.*?)</pre>', proc.stdout)
            self.assertIsNotNone(res)
            self.assertEqual(res.group(1), 'OK', res.group(1))


if __name__ == '__main__':
    unittest.main()
