import ast, unittest
from pathlib import Path

FORBIDDEN = ('rclpy', 'ros_gz_interfaces', 'sauvc_sim', 'gz', 'ignition')
ROOT = Path(__file__).resolve().parents[1] / 'auv_autonomy'


class NoSimulatorImports(unittest.TestCase):
    def test_pure_python(self):
        bad = []
        for f in ROOT.rglob('*.py'):
            for n in ast.walk(ast.parse(f.read_text())):
                names = [a.name for a in n.names] if isinstance(n, ast.Import) else \
                        [n.module or ''] if isinstance(n, ast.ImportFrom) else []
                bad += [f'{f.name}: {m}' for m in names if m.split('.')[0] in FORBIDDEN]
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
