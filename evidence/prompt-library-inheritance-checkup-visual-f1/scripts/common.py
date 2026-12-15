from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stand import OWNER_ID, CHAT_A, CHAT_B, CHAT_C, make_init_data  # noqa: E402

KEY = "prompts.checkup_system_prompt"
LOCAL_A = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ ЧАТА A\n"
    "Собственная редакция чата для проверки наследования.\n"
    "Стиль и форма — по действующему промпту.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
LOCAL_A_2 = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ ЧАТА A (ИЗМЕНЕНА В ДРУГОМ ОКНЕ)\n"
    "Проверка конфликта без частичной записи.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)
LOCAL_B = (
    "ЛОКАЛЬНАЯ ВЕРСИЯ ЧАТА B\n"
    "Независимый чат со своей редакцией.\n\n"
    "ОБЪЁМ: не больше {max_symbols} символов."
)


class Api:
    def __init__(self, base: str = "http://127.0.0.1:47841"):
        self.base = base.rstrip("/")
        self.s = requests.Session()
        self.init = make_init_data(OWNER_ID)

    def headers(self, chat_id: int | None = None) -> dict:
        h = {"X-Telegram-Init-Data": self.init}
        if chat_id is not None:
            h["X-Chat-Id"] = str(chat_id)
        return h

    def reset(self):
        r = self.s.post(self.base + "/__stand__/reset", timeout=30)
        r.raise_for_status()
        return r.json()

    def config(self, chat_id: int | None = None) -> dict:
        r = self.s.get(self.base + "/api/config", headers=self.headers(chat_id),
                       timeout=30)
        r.raise_for_status()
        return r.json()

    def prompt_item(self, chat_id: int | None, key: str = KEY) -> dict:
        cfg = self.config(chat_id)
        for item in cfg.get("items") or []:
            if item.get("key") == key:
                return item
        raise KeyError(key)

    def chat_token(self, chat_id: int) -> str:
        return self.config(chat_id)["updated_at"]

    def save_global(self, key: str, value: str):
        r = self.s.post(self.base + "/api/config",
                        headers=self.headers(),
                        json={"items": [{"key": key, "value": value}]},
                        timeout=30)
        r.raise_for_status()
        return r.json()

    def save_chat(self, chat_id: int, key: str, value: str, *,
                  expected_updated_at: str | None = None):
        if expected_updated_at is None:
            expected_updated_at = self.chat_token(chat_id)
        r = self.s.post(self.base + "/api/config",
                        headers=self.headers(chat_id),
                        json={"items": [{"key": key, "value": value}],
                              "updated_at": expected_updated_at},
                        timeout=30)
        r.raise_for_status()
        return r.json()

    def versions(self, key: str, chat_id: int | None = None) -> dict:
        r = self.s.get(self.base + "/api/prompts/" + key + "/versions",
                       headers=self.headers(chat_id), timeout=30)
        r.raise_for_status()
        return r.json()

    def inherit_api(self, chat_id: int, key: str, expected_updated_at: str | None = None):
        if expected_updated_at is None:
            expected_updated_at = self.chat_token(chat_id)
        r = self.s.delete(self.base + "/api/config/chat/" + key,
                          headers=self.headers(chat_id),
                          params={"expected_updated_at": expected_updated_at},
                          timeout=30)
        return r

    def state(self) -> dict:
        r = self.s.get(self.base + "/__stand__/state", timeout=20)
        r.raise_for_status()
        return r.json()

    def chat_versions(self, chat_id: int, key: str = KEY) -> dict:
        return self.versions(key, chat_id)


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def factory_checkup_prompt() -> str:
    # Read exact candidate bytes from the checked-out worktree module.
    worktree = HERE.parents[2]
    sys.path.insert(0, str(worktree))
    from services.checkup_prompts import CHECKUP_SYSTEM_PROMPT
    return CHECKUP_SYSTEM_PROMPT
