"""失敗の種類と終了コード。エージェントが終了コードと JSON で見分けられるようにする。"""
from __future__ import annotations

EXIT_OK = 0
EXIT_USAGE = 2      # コマンドかレシピの書き間違い
EXIT_INPUT = 3      # 入力が読めない(画像・SVG・計画)
EXIT_MISSING = 4    # 追加の部品が入っていない(例: MCP の部品)
EXIT_OUTPUT = 5     # 書き出しに失敗した(場所がない、上書き禁止など)


class NazoriError(Exception):
    """理由(message)と直し方(hint)を持つ失敗。details は場所つきの細かい間違いの一覧。"""

    exit_code = EXIT_USAGE
    kind = "error"

    def __init__(self, message: str, hint: str | None = None, details: list[dict] | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details or []

    def to_dict(self) -> dict:
        d = {"kind": self.kind, "exit": self.exit_code, "message": self.message}
        if self.hint:
            d["hint"] = self.hint
        if self.details:
            d["details"] = self.details
        return d


class UsageError(NazoriError):
    exit_code, kind = EXIT_USAGE, "usage"


class RecipeError(NazoriError):
    exit_code, kind = EXIT_USAGE, "recipe_invalid"


class InputError(NazoriError):
    exit_code, kind = EXIT_INPUT, "input_unreadable"


class MissingExtraError(NazoriError):
    exit_code, kind = EXIT_MISSING, "missing_extra"


class OutputError(NazoriError):
    exit_code, kind = EXIT_OUTPUT, "output_failed"
