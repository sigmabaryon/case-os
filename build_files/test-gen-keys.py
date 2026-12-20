#!/usr/bin/env python3
"""Unit tests for build_files/gen-keys.py (stdlib only)."""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = ROOT / "build_files" / "gen-keys.py"


def load_module():
    spec = importlib.util.spec_from_file_location("gen_keys", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GEN_KEYS = load_module()

# Copy of ghostty 1.4.0 `ghostty +list-keybinds --default` (inline so the test has no external path).
GHOSTTY_REFERENCE = """keybind = ctrl+shift+,=reload_config
keybind = ctrl+,=open_config:os_open
keybind = copy=copy_to_clipboard:mixed
keybind = paste=paste_from_clipboard
keybind = ctrl+insert=copy_to_clipboard:mixed
keybind = shift+insert=paste_from_selection
keybind = ctrl+shift+c=copy_to_clipboard:mixed
keybind = ctrl+shift+v=paste_from_clipboard
keybind = ctrl+==increase_font_size:1
keybind = ctrl++=increase_font_size:1
keybind = ctrl+-=decrease_font_size:1
keybind = ctrl+0=reset_font_size
keybind = super+ctrl+shift+j=write_screen_file:copy,plain
keybind = ctrl+shift+j=write_screen_file:paste,plain
keybind = ctrl+alt+shift+j=write_screen_file:open,plain
keybind = shift+arrow_left=adjust_selection:left
keybind = shift+arrow_right=adjust_selection:right
keybind = shift+arrow_up=adjust_selection:up
keybind = shift+arrow_down=adjust_selection:down
keybind = shift+page_up=scroll_page_up
keybind = shift+page_down=scroll_page_down
keybind = shift+home=scroll_to_top
keybind = shift+end=scroll_to_bottom
keybind = ctrl+shift+tab=previous_tab
keybind = ctrl+tab=next_tab
keybind = ctrl+shift+n=new_window
keybind = ctrl+shift+w=close_tab:this
keybind = ctrl+shift+q=quit
keybind = alt+f4=close_window
keybind = ctrl+shift+t=new_tab
keybind = ctrl+shift+arrow_left=previous_tab
keybind = ctrl+shift+arrow_right=next_tab
keybind = ctrl+page_up=previous_tab
keybind = ctrl+page_down=next_tab
keybind = ctrl+shift+o=new_split:right
keybind = ctrl+shift+e=new_split:down
keybind = super+ctrl+[=goto_split:previous
keybind = super+ctrl+]=goto_split:next
keybind = ctrl+alt+arrow_up=goto_split:up
keybind = ctrl+alt+arrow_down=goto_split:down
keybind = ctrl+alt+arrow_left=goto_split:left
keybind = ctrl+alt+arrow_right=goto_split:right
keybind = super+ctrl+shift+arrow_up=resize_split:up,10
keybind = super+ctrl+shift+arrow_down=resize_split:down,10
keybind = super+ctrl+shift+arrow_left=resize_split:left,10
keybind = super+ctrl+shift+arrow_right=resize_split:right,10
keybind = ctrl+shift+arrow_up=jump_to_prompt:-1
keybind = ctrl+shift+arrow_down=jump_to_prompt:1
keybind = ctrl+shift+page_up=move_tab:-1
keybind = ctrl+shift+page_down=move_tab:1
keybind = ctrl+shift+f=start_search
keybind = escape=end_search
keybind = ctrl+shift+i=inspector:toggle
keybind = ctrl+shift+a=select_all
keybind = alt+digit_1=goto_tab:1
keybind = alt+1=goto_tab:1
keybind = alt+digit_2=goto_tab:2
keybind = alt+2=goto_tab:2
keybind = alt+digit_3=goto_tab:3
keybind = alt+3=goto_tab:3
keybind = alt+digit_4=goto_tab:4
keybind = alt+4=goto_tab:4
keybind = alt+digit_5=goto_tab:5
keybind = alt+5=goto_tab:5
keybind = alt+digit_6=goto_tab:6
keybind = alt+6=goto_tab:6
keybind = alt+digit_7=goto_tab:7
keybind = alt+7=goto_tab:7
keybind = alt+digit_8=goto_tab:8
keybind = alt+8=goto_tab:8
keybind = alt+9=last_tab
keybind = ctrl+enter=toggle_fullscreen
keybind = ctrl+shift+enter=toggle_split_zoom
keybind = ctrl+shift+p=toggle_command_palette
"""

GHOSTTY_EXPECTED = [
    ("ctrl+shift+,", "reload_config"),
    ("ctrl+,", "open_config:os_open"),
    ("copy", "copy_to_clipboard:mixed"),
    ("paste", "paste_from_clipboard"),
    ("ctrl+insert", "copy_to_clipboard:mixed"),
    ("shift+insert", "paste_from_selection"),
    ("ctrl+shift+c", "copy_to_clipboard:mixed"),
    ("ctrl+shift+v", "paste_from_clipboard"),
    ("ctrl+=", "increase_font_size:1"),
    ("ctrl++", "increase_font_size:1"),
    ("ctrl+-", "decrease_font_size:1"),
    ("ctrl+0", "reset_font_size"),
    ("super+ctrl+shift+j", "write_screen_file:copy,plain"),
    ("ctrl+shift+j", "write_screen_file:paste,plain"),
    ("ctrl+alt+shift+j", "write_screen_file:open,plain"),
    ("shift+arrow_left", "adjust_selection:left"),
    ("shift+arrow_right", "adjust_selection:right"),
    ("shift+arrow_up", "adjust_selection:up"),
    ("shift+arrow_down", "adjust_selection:down"),
    ("shift+page_up", "scroll_page_up"),
    ("shift+page_down", "scroll_page_down"),
    ("shift+home", "scroll_to_top"),
    ("shift+end", "scroll_to_bottom"),
    ("ctrl+shift+tab", "previous_tab"),
    ("ctrl+tab", "next_tab"),
    ("ctrl+shift+n", "new_window"),
    ("ctrl+shift+w", "close_tab:this"),
    ("ctrl+shift+q", "quit"),
    ("alt+f4", "close_window"),
    ("ctrl+shift+t", "new_tab"),
    ("ctrl+shift+arrow_left", "previous_tab"),
    ("ctrl+shift+arrow_right", "next_tab"),
    ("ctrl+page_up", "previous_tab"),
    ("ctrl+page_down", "next_tab"),
    ("ctrl+shift+o", "new_split:right"),
    ("ctrl+shift+e", "new_split:down"),
    ("super+ctrl+[", "goto_split:previous"),
    ("super+ctrl+]", "goto_split:next"),
    ("ctrl+alt+arrow_up", "goto_split:up"),
    ("ctrl+alt+arrow_down", "goto_split:down"),
    ("ctrl+alt+arrow_left", "goto_split:left"),
    ("ctrl+alt+arrow_right", "goto_split:right"),
    ("super+ctrl+shift+arrow_up", "resize_split:up,10"),
    ("super+ctrl+shift+arrow_down", "resize_split:down,10"),
    ("super+ctrl+shift+arrow_left", "resize_split:left,10"),
    ("super+ctrl+shift+arrow_right", "resize_split:right,10"),
    ("ctrl+shift+arrow_up", "jump_to_prompt:-1"),
    ("ctrl+shift+arrow_down", "jump_to_prompt:1"),
    ("ctrl+shift+page_up", "move_tab:-1"),
    ("ctrl+shift+page_down", "move_tab:1"),
    ("ctrl+shift+f", "start_search"),
    ("escape", "end_search"),
    ("ctrl+shift+i", "inspector:toggle"),
    ("ctrl+shift+a", "select_all"),
    ("alt+digit_1", "goto_tab:1"),
    ("alt+1", "goto_tab:1"),
    ("alt+digit_2", "goto_tab:2"),
    ("alt+2", "goto_tab:2"),
    ("alt+digit_3", "goto_tab:3"),
    ("alt+3", "goto_tab:3"),
    ("alt+digit_4", "goto_tab:4"),
    ("alt+4", "goto_tab:4"),
    ("alt+digit_5", "goto_tab:5"),
    ("alt+5", "goto_tab:5"),
    ("alt+digit_6", "goto_tab:6"),
    ("alt+6", "goto_tab:6"),
    ("alt+digit_7", "goto_tab:7"),
    ("alt+7", "goto_tab:7"),
    ("alt+digit_8", "goto_tab:8"),
    ("alt+8", "goto_tab:8"),
    ("alt+9", "last_tab"),
    ("ctrl+enter", "toggle_fullscreen"),
    ("ctrl+shift+enter", "toggle_split_zoom"),
    ("ctrl+shift+p", "toggle_command_palette"),
]


class GenKeysTests(unittest.TestCase):
    def test_ghostty_reference_dump(self):
        lines = GHOSTTY_REFERENCE.splitlines()
        self.assertEqual(len(lines), len(GHOSTTY_EXPECTED))
        for line, expected in zip(lines, GHOSTTY_EXPECTED):
            self.assertEqual(GEN_KEYS.parse_ghostty_keybind_line(line), expected)
        self.assertEqual(
            GEN_KEYS.parse_ghostty_keybind_line("keybind = ctrl+==increase_font_size:1"),
            ("ctrl+=", "increase_font_size:1"),
        )
        self.assertEqual(
            GEN_KEYS.parse_ghostty_keybind_line("keybind = ctrl++=increase_font_size:1"),
            ("ctrl++", "increase_font_size:1"),
        )
        self.assertEqual(
            GEN_KEYS.parse_ghostty_keybind_line("keybind = super+ctrl+[=goto_split:previous"),
            ("super+ctrl+[", "goto_split:previous"),
        )
        self.assertIsNone(GEN_KEYS.parse_ghostty_keybind_line("theme = Dark Modern HC"))

    def test_ghostty_clear_and_unbind(self):
        defaults = [
            {"chord": "ctrl+shift+t", "desc": "New tab", "action": "new_tab"},
            {"chord": "alt+9", "desc": "Go to the last tab", "action": "last_tab"},
        ]
        self.assertEqual(GEN_KEYS.build_ghostty_rows(defaults, [("clear", None, None)]), [])
        self.assertEqual(
            GEN_KEYS.build_ghostty_rows(
                defaults, [("unbind", "ctrl+shift+t", "unbind")]
            ),
            [("alt+9", "Go to the last tab")],
        )
        self.assertEqual(
            GEN_KEYS.build_ghostty_rows(
                defaults, [("bind", "ctrl+shift+e", "new_split:down")]
            ),
            [
                ("ctrl+shift+t", "New tab"),
                ("alt+9", "Go to the last tab"),
                ("ctrl+shift+e", "New split: down"),
            ],
        )

    def test_strip_jsonc_keeps_comment_in_string_and_drops_trailing_commas(self):
        source = """
        {
          // a line comment
          "url": "https://example.com/a//b", // trailing comment
          "list": [1, 2, ],
          "nested": {"x": true, },
        }
        """
        self.assertEqual(
            json.loads(GEN_KEYS.strip_jsonc(source)),
            {"url": "https://example.com/a//b", "list": [1, 2], "nested": {"x": True}},
        )

    def test_zed_humanize_examples(self):
        self.assertEqual(
            GEN_KEYS.humanize_zed_action("file_finder::Toggle"),
            "File finder: toggle",
        )
        self.assertEqual(
            GEN_KEYS.humanize_zed_action("dev::OpenLanguageServerLogs"),
            "Dev: open language server logs",
        )
        self.assertEqual(
            GEN_KEYS.format_zed_args({"task_name": "lazygit", "reveal_target": "center"}),
            ' "lazygit"',
        )
        self.assertEqual(
            GEN_KEYS.format_zed_args({"replace_enabled": True}),
            " (replace enabled)",
        )
        self.assertEqual(
            GEN_KEYS.zed_context_suffix("Editor && extension == py"),
            " in Python files",
        )
        self.assertEqual(
            GEN_KEYS.zed_context_suffix("EmptyPane || SharedScreen"),
            " with no file open",
        )

    def test_herdr_override_in_place(self):
        defaults = [
            {
                "chord": "prefix+h",
                "action": "focus_pane_left",
                "desc": "Focus the pane to the left",
            },
            {
                "chord": "prefix+j",
                "action": "focus_pane_down",
                "desc": "Focus the pane below",
            },
        ]
        shipped = [("focus_pane_left", ["prefix+h", "ctrl+alt+h"])]
        self.assertEqual(
            GEN_KEYS.build_herdr_rows(defaults, shipped),
            [
                ("prefix+h", "Focus the pane to the left"),
                ("ctrl+alt+h", "Focus the pane to the left"),
                ("prefix+j", "Focus the pane below"),
            ],
        )

    def test_yazi_override_of_l(self):
        defaults = [
            {"chord": "h", "desc": "Back to the parent directory"},
            {"chord": "l", "desc": "Enter the child directory"},
            {"chord": "j", "desc": "Next file"},
        ]
        shipped = GEN_KEYS.parse_yazi_keymap(
            ROOT / GEN_KEYS.SHIPPED_CONFIGS["yazi"]
        )
        rows = GEN_KEYS.build_zed_or_yazi_rows(
            defaults, shipped, keep_curated_desc=False
        )
        self.assertEqual(rows[:3], [
            ("h", "Back to the parent directory"),
            ("l", "Enter the child directory, or open the file"),
            ("j", "Next file"),
        ])
        self.assertIn(("T", "Maximize or restore the preview pane"), rows)

    def test_zed_override_uses_shipped_desc_when_action_differs(self):
        defaults = [
            {"chord": "ctrl-k", "action": "editor::Format", "desc": "Format the file"},
            {"chord": "ctrl-p", "action": "file_finder::Toggle", "desc": "Find a file"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "keymap.json"
            path.write_text(
                json.dumps(
                    [
                        {
                            "bindings": {
                                "ctrl-k": "editor::Format",
                                "ctrl-p": "editor::Hover",
                            }
                        }
                    ]
                ),
                encoding="utf-8",
            )
            shipped = GEN_KEYS.parse_zed_keymap(path)
        self.assertEqual(
            shipped,
            [
                {"chord": "ctrl-k", "desc": "Editor: format", "action": "editor::Format"},
                {"chord": "ctrl-p", "desc": "Editor: hover", "action": "editor::Hover"},
            ],
        )
        self.assertEqual(
            GEN_KEYS.build_zed_or_yazi_rows(defaults, shipped, keep_curated_desc=True),
            [
                ("ctrl-k", "Format the file"),
                ("ctrl-p", "Editor: hover"),
            ],
        )

    def test_missing_source_file_exits_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build_files").mkdir()
            shutil.copy(ROOT / "build_files" / "keys.toml", root / "build_files" / "keys.toml")
            (root / "theme").mkdir()
            shutil.copy(
                ROOT / "theme" / "dark-modern-hc.toml",
                root / "theme" / "dark-modern-hc.toml",
            )
            result = subprocess.run(
                [sys.executable, str(MODULE_PATH), "--root", str(root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("gen-keys: ", result.stderr)
            self.assertIn("missing file", result.stderr)

    @unittest.skipUnless(shutil.which("ghostty"), "ghostty not on PATH")
    def test_verify_ghostty_cli(self):
        result = subprocess.run(
            [sys.executable, str(MODULE_PATH), "--verify-ghostty", "--root", str(ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
