"""Audit deliverable, including the code available on a clean machine."""
import ast
import unittest
import sys
import build


class Deliverable(unittest.TestCase):
    def test_release(self):
        self.assertIn("alpha.3-linux-amd64.deb",build.NAME)
        launcher=(build.HERE/"simon-studio.desktop").read_text()
        self.assertIn("Terminal=false",launcher)
        self.assertIn("/opt/simon-studio/start.py",launcher)

    def test_only_local_imports_plus_stdlib(self):
        files={k:v for k,v in build.code_files().items() if k.endswith(".py")}
        self.assertEqual(set(files),{"start.py","engine.py","link.py","profiles.py","setup_state.py","guide.py",
                         "helpdesk.py","soundio.py","steve/__init__.py","steve/commands.py",
                         "steve/dialogue.py","installer/__init__.py","installer/voice.py"})
        modules={k.split(".")[0].split("/")[0] for k in files}
        for filename, code in files.items():
            compile(code,filename,"exec")
            for node in ast.walk(ast.parse(code)):
                if isinstance(node,ast.Import):
                    names=[a.name for a in node.names]
                elif isinstance(node,ast.ImportFrom):
                    names=[node.module]
                else:
                    continue
                for name in names:
                    self.assertIn(name.split(".")[0],modules | sys.stdlib_module_names)


if __name__=="__main__":
    unittest.main()
