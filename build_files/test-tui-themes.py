#!/usr/bin/env python3
"""Tests for generated TUI themes and the per-user seeding step (stdlib only)."""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
if (HERE / "system_files").is_dir():
    REPO = HERE  # /ctx in the container build
else:
    REPO = HERE.parent
SHARE = REPO / "system_files/usr/share/case-os"
STEP = REPO / "system_files/usr/libexec/case-os/user-setup.d/17-tui-themes"
PALETTE = tomllib.loads((REPO / "theme/dark-modern-hc.toml").read_text(encoding="utf-8"))


class GeneratedThemeTests(unittest.TestCase):
    def test_opencode_theme(self):
        path = SHARE / "opencode/themes/dark-modern-hc.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["$schema"], "https://opencode.ai/theme.json")
        base = data["base"]
        self.assertEqual(base["background"]["base"], PALETTE["base"]["bg"])
        self.assertEqual(base["text"]["base"], PALETTE["base"]["fg"])
        for group in ("border", "scrollbar", "diff", "syntax", "markdown"):
            self.assertIn(group, base)
        for key in ("comment", "keyword", "function", "variable", "string",
                    "number", "type", "operator", "punctuation"):
            self.assertIn(key, base["syntax"])
            self.assertTrue(base["syntax"][key].startswith("#"))
        hue = data["dark"]["hue"]
        steps = ("100", "200", "300", "400", "500", "600", "700", "800", "900")
        for name in ("gray", "red", "orange", "yellow", "green", "cyan", "blue", "purple"):
            self.assertEqual(sorted(hue[name]), sorted(steps), name)
            for step in steps:
                self.assertRegex(hue[name][step], r"^#[0-9a-f]{6}$")
        for alias in ("accent", "interactive", "neutral"):
            self.assertIn(alias, hue)
        self.assertEqual(base["categorical"], ["blue", "purple", "green", "orange", "red"])

    def test_agy_theme(self):
        path = SHARE / "agy/themes/dark-modern-hc.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "Dark Modern HC")
        self.assertEqual(data["base"], "dark")
        self.assertIs(data["light"], False)
        self.assertIs(data["paintScreen"], False)
        colors = data["colors"]
        self.assertEqual(len(colors), 23)
        self.assertEqual(colors["bg"], PALETTE["base"]["bg"])
        self.assertEqual(colors["fg"], PALETTE["base"]["fg"])
        code = data["code"]
        self.assertEqual(len(code), 13)
        self.assertEqual(code["keyword"], PALETTE["syntax"]["keyword"])
        for value in list(colors.values()) + list(code.values()) + [data["cursor"]]:
            self.assertRegex(value, r"^#[0-9a-f]{6}$")

    def test_codex_theme(self):
        path = SHARE / "codex/themes/dark-modern-hc.tmTheme"
        root = ET.parse(path).getroot()
        self.assertEqual(root.tag, "plist")
        dict_element = root.find("dict")
        self.assertIsNotNone(dict_element)
        text = path.read_text(encoding="utf-8")
        self.assertIn("<string>Dark Modern HC</string>", text)
        self.assertIn(PALETTE["base"]["bg"], text)
        self.assertIn(PALETTE["syntax"]["keyword"], text)

    def test_wiremix_theme(self):
        path = SHARE / "wiremix/wiremix.toml"
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["theme"], "dark-modern-hc")
        theme = data["themes"]["dark-modern-hc"]
        expected_keys = {
            "default_device", "default_stream", "selector", "tab", "tab_selected",
            "tab_marker", "list_more", "node_title", "node_target", "volume",
            "volume_empty", "volume_filled", "meter_inactive", "meter_active",
            "meter_overload", "meter_center_inactive", "meter_center_active",
            "config_device", "config_profile", "dropdown_icon", "dropdown_border",
            "dropdown_item", "dropdown_selected", "dropdown_more", "help_border",
            "help_item", "help_more",
        }
        self.assertEqual(set(theme), expected_keys)
        for style in theme.values():
            self.assertIsInstance(style, dict)
            self.assertTrue(set(style) <= {"fg", "bg", "add_modifier"})
            for key in ("fg", "bg"):
                if key in style:
                    self.assertRegex(style[key], r"^#[0-9a-f]{6}$")
        self.assertEqual(theme["meter_active"]["fg"], PALETTE["ansi"]["green"])

    def test_calinator_theme(self):
        data = tomllib.loads((SHARE / "calinator/dark-modern-hc/colors.toml").read_text(encoding="utf-8"))
        self.assertEqual(data.pop("mode"), "dark")
        self.assertEqual(data["background"], PALETTE["base"]["bg"])
        self.assertEqual(set(data), {"background", "foreground", "muted", "selection", "accent",
                                     "red", "green", "yellow", "blue", "magenta"})
        for value in data.values():
            self.assertRegex(value, r"^#[0-9a-f]{6}$")

    def test_existing_generated_files_parse(self):
        tomllib.loads((SHARE / "herdr/theme.toml").read_text(encoding="utf-8"))
        json.loads((SHARE / "zed/themes/Dark Modern HC.json").read_text(encoding="utf-8"))
        json.loads((SHARE / "claude/themes/vscode-dark-modern.json").read_text(encoding="utf-8"))
        json.loads((SHARE / "theme/glamour.json").read_text(encoding="utf-8"))
        tomllib.loads((REPO / "system_files/usr/share/vicinae/themes/dark-modern-hc.toml").read_text(encoding="utf-8"))


    def test_ansi_inheriting_configs_have_no_fixed_colors(self):
        for rel in ("starship.toml", "yazi/theme.toml"):
            text = (SHARE / rel).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"#[0-9a-fA-F]{6}\b", rel)


class SeedingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.config = self.root / "config"
        self.state = self.root / "state"

    def tearDown(self):
        self.tmp.cleanup()

    def env(self):
        return {
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.config),
            "XDG_STATE_HOME": str(self.state),
            "CASE_OS_SHARE": str(SHARE),
            "CASE_OS_TUI_THEMES_ALLOW_ROOT": "1",
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        }

    def run_step(self):
        return subprocess.run(
            ["bash", str(STEP)],
            env=self.env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )

    def test_fresh_seed_idempotent(self):
        first = self.run_step()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("opencode", first.stdout)
        self.assertIn("codex", first.stdout)
        self.assertIn("agy", first.stdout)
        self.assertIn("wiremix", first.stdout)

        opencode_theme = self.config / "opencode/themes/dark-modern-hc.json"
        codex_theme = self.home / ".codex/themes/dark-modern-hc.tmTheme"
        agy_theme = self.home / ".gemini/antigravity-cli/themes/dark-modern-hc.json"
        self.assertTrue(opencode_theme.is_symlink())
        self.assertEqual(opencode_theme.resolve(), (SHARE / "opencode/themes/dark-modern-hc.json").resolve())
        self.assertTrue(codex_theme.is_symlink())
        self.assertTrue(agy_theme.is_symlink())
        self.assertTrue(opencode_theme.exists() and codex_theme.exists() and agy_theme.exists())

        cli = json.loads((self.config / "opencode/cli.json").read_text(encoding="utf-8"))
        self.assertEqual(cli["theme"], {"name": "dark-modern-hc", "mode": "dark"})
        codex_conf = tomllib.loads((self.home / ".codex/config.toml").read_text(encoding="utf-8"))
        self.assertEqual(codex_conf["tui"]["theme"], "dark-modern-hc")
        agy = json.loads((self.home / ".gemini/antigravity-cli/settings.json").read_text(encoding="utf-8"))
        self.assertEqual(agy["colorScheme"], "Dark Modern HC")
        wiremix = tomllib.loads((self.config / "wiremix/wiremix.toml").read_text(encoding="utf-8"))
        self.assertEqual(wiremix["theme"], "dark-modern-hc")
        self.assertIn("dark-modern-hc", wiremix["themes"])

        files = [
            opencode_theme, codex_theme, agy_theme,
            self.config / "opencode/cli.json",
            self.home / ".codex/config.toml",
            self.home / ".gemini/antigravity-cli/settings.json",
            self.config / "wiremix/wiremix.toml",
        ]
        calinator = self.home / ".config/omarchy/current/theme"
        self.assertEqual(calinator.resolve(), (SHARE / "calinator/dark-modern-hc").resolve())
        self.assertTrue((calinator / "colors.toml").is_file())
        files.append(calinator)
        stamps = [p.lstat().st_mtime_ns for p in files]
        second = self.run_step()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, "")
        self.assertEqual([p.lstat().st_mtime_ns for p in files], stamps)

    def test_a_real_omarchy_is_left_alone(self):
        (self.home / ".local/state/omarchy").mkdir(parents=True)
        self.assertEqual(self.run_step().returncode, 0)
        self.assertFalse((self.home / ".config/omarchy").exists())

    def test_existing_user_values_kept(self):
        # Pre-existing files with values the user chose, including some files not symlinks.
        (self.config / "opencode/themes").mkdir(parents=True)
        custom_theme = self.config / "opencode/themes/dark-modern-hc.json"
        custom_theme.write_text('{"custom": true}\n', encoding="utf-8")
        cli = self.config / "opencode/cli.json"
        cli.write_text(json.dumps({
            "tabs": {"mode": "off"},
            "theme": {"name": "tokyo-night", "mode": "light"},
        }) + "\n", encoding="utf-8")
        codex_dir = self.home / ".codex"
        codex_dir.mkdir(parents=True)
        codex_conf = codex_dir / "config.toml"
        codex_conf.write_text(
            '# keep this comment\nmodel = "gpt-5"\n\n[tui]\ntheme = "dracula"\n',
            encoding="utf-8",
        )
        agy_dir = self.home / ".gemini/antigravity-cli"
        agy_dir.mkdir(parents=True)
        agy_settings = agy_dir / "settings.json"
        agy_settings.write_text(
            json.dumps({"colorScheme": "terminal", "notifications": False}) + "\n",
            encoding="utf-8",
        )
        wiremix_dir = self.config / "wiremix"
        wiremix_dir.mkdir(parents=True)
        wiremix = wiremix_dir / "wiremix.toml"
        wiremix.write_text(
            'theme = "nocolor"\n\n[themes.dark-modern-hc]\n'
            'volume = { fg = "#ffffff", add_modifier = "BOLD" }\n',
            encoding="utf-8",
        )
        before = {
            custom_theme: custom_theme.read_text(encoding="utf-8"),
            cli: cli.read_text(encoding="utf-8"),
            codex_conf: codex_conf.read_text(encoding="utf-8"),
            agy_settings: agy_settings.read_text(encoding="utf-8"),
            wiremix: wiremix.read_text(encoding="utf-8"),
        }
        result = self.run_step()
        self.assertEqual(result.returncode, 0, result.stderr)
        for path, text in before.items():
            self.assertEqual(path.read_text(encoding="utf-8"), text, path)
        self.assertFalse(custom_theme.is_symlink())
        self.assertEqual(
            json.loads(cli.read_text(encoding="utf-8"))["theme"],
            {"name": "tokyo-night", "mode": "light"},
        )
        self.assertEqual(
            json.loads(agy_settings.read_text(encoding="utf-8"))["colorScheme"],
            "terminal",
        )
        # Missing keys are added without overriding existing ones.
        (self.config / "opencode/cli.json").write_text(
            json.dumps({"tabs": {"mode": "off"}}) + "\n", encoding="utf-8"
        )
        (codex_conf).write_text('model = "gpt-5"\n', encoding="utf-8")
        (agy_settings).write_text(json.dumps({"notifications": False}) + "\n", encoding="utf-8")
        (wiremix).write_text('fps = 30.0\n', encoding="utf-8")
        result = self.run_step()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(cli.read_text(encoding="utf-8")),
            {"tabs": {"mode": "off"}, "theme": {"name": "dark-modern-hc", "mode": "dark"}},
        )
        parsed_codex = tomllib.loads(codex_conf.read_text(encoding="utf-8"))
        self.assertEqual(parsed_codex["model"], "gpt-5")
        self.assertEqual(parsed_codex["tui"]["theme"], "dark-modern-hc")
        self.assertIn("[tui]", codex_conf.read_text(encoding="utf-8"))
        parsed_agy = json.loads(agy_settings.read_text(encoding="utf-8"))
        self.assertIs(parsed_agy["notifications"], False)
        self.assertEqual(parsed_agy["colorScheme"], "Dark Modern HC")
        parsed_wiremix = tomllib.loads(wiremix.read_text(encoding="utf-8"))
        self.assertEqual(parsed_wiremix["fps"], 30.0)
        self.assertEqual(parsed_wiremix["theme"], "dark-modern-hc")
        self.assertIn("dark-modern-hc", parsed_wiremix["themes"])

    def test_invalid_user_files_left_alone(self):
        (self.config / "opencode").mkdir(parents=True)
        cli = self.config / "opencode/cli.json"
        cli.write_text("{not json\n", encoding="utf-8")
        self.home.joinpath(".codex").mkdir(parents=True)
        codex_conf = self.home / ".codex/config.toml"
        codex_conf.write_text("[tui\n", encoding="utf-8")
        result = self.run_step()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not valid JSON", result.stderr)
        self.assertIn("codex config.toml", result.stderr)
        self.assertEqual(cli.read_text(encoding="utf-8"), "{not json\n")
        self.assertEqual(codex_conf.read_text(encoding="utf-8"), "[tui\n")


if __name__ == "__main__":
    unittest.main()
