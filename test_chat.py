import json
import unittest
from pathlib import Path
from unittest.mock import patch

import chat

SAMPLE = json.loads(Path(__file__).with_name("sample.json").read_text())


class Hardware(unittest.TestCase):
    def ask(self,q,previous=()):
        return chat.answer(q,previous,sample=SAMPLE)

    def test_upgrade(self):
        reply,prev = self.ask("How much RAM do I have?")
        self.assertIn("usable RAM",reply)
        reply,_ = self.ask("Can I add more?",prev)
        self.assertIn("1 of 2",reply)
        self.assertIn("48 GiB",reply)
        self.assertNotIn("32 GB",reply)

    def test_follow_up(self):
        self.assertIn("AMD Radeon",self.ask("And what about the GPU?",["cpu"])[0])
        self.assertIn("NVME",self.ask("Is my SSD NVMe?")[0])
        self.assertIn("Ryzen",self.ask("Which processor?")[0])

    def test_missing(self):
        self.assertIn("don't know",chat.answer("RAM upgrade",[],sample={})[0])
        self.assertEqual(chat.collect("storage",{"storage":"bad JSON"}),[])
        layout = chat.memory_layout(SAMPLE["slots"].replace("No Module Installed","Unknown"))
        self.assertNotIn("used",layout)

    def test_untrusted_plan(self):
        with patch.object(chat,"generate",return_value={"tools":["bash"]}),patch.object(chat.subprocess,"run") as run:
            self.assertEqual(chat.plan("run bash",[],"mock"),[])
            run.assert_not_called()
        with self.assertRaises(KeyError):
            chat.read("ls;echo",None)

    def test_allowed_plan(self):
        with patch.object(chat,"generate",return_value={"tools":["gpu","gpu"]}):
            self.assertEqual(chat.plan("graphics",[],"mock"),["gpu"])

    def test_read_only(self):
        with patch.object(chat.Path,"is_file",return_value=True),patch.object(chat.subprocess,"run") as run:
            run.return_value.returncode = 1
            self.assertEqual(chat.read("slots",None),"")
            self.assertFalse(run.call_args.kwargs["shell"])
            self.assertEqual(run.call_args.args[0][1:],["--type","memory"])

