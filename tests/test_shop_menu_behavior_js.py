"""Real JS regression for the scoped menu-behavior admin draft.

The Vue component lives in ``web/app.js``; these tests extract the
``shopMenuBehavior*`` method block and execute it in Node with a controlled
``this``/API so scope switching, late responses, origin-tagged saves and the
dirty/leave guard are observable without a browser.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
ROOT = Path(__file__).resolve().parents[1]


NODE_SCRIPT = r"""
const fs = require('fs');
const src = fs.readFileSync(process.cwd() + '/web/app.js', 'utf8');
const start = src.indexOf('      shopMenuBehaviorScopeKey: function');
const end = src.indexOf('      loadShopTimers: async function');
if (start < 0 || end < 0 || end <= start) throw new Error('method block not found');
let block = src.slice(start, end).trim();
if (block.endsWith(',')) block = block.slice(0, -1);
const methods = eval('({' + block + '})');

const server = {
  '111': { tier_wait_seconds: 30, idle_ttl_seconds: 120 },
  '222': { tier_wait_seconds: 45, idle_ttl_seconds: 300 },
};
let pending111 = null;
let pendingPost = null;
let delayPost = false;

function makeHarness(active) {
  const h = {
    activeChatId: active,
    isGlobalAdmin: true,
    shopMenuBehaviorEpoch: 0,
    shopMenuBehaviorDrafts: {},
    shopMenuBehaviorDraft: null,
    shopMenuBehavior: null,
    shopMenuBehaviorBusy: false,
    shopMenuBehaviorError: '',
    shopMenuBehaviorNotice: '',
    shopMenuBehaviorDraftOriginal: '',
    posts: [],
    async api(url, opts) {
      const chatId = opts && opts.chatId;
      const key = String(chatId == null ? 'global' : chatId);
      if ((!opts || !opts.method) || opts.method === 'GET') {
        if (key === '111' && pending111) {
          return await new Promise((resolve) => {
            pending111 = resolve;
          }).then(() => reply(key));
        }
        return reply(key);
      }
      const body = JSON.parse(opts.body || '{}');
      h.posts.push({ chatId, body });
      const apply = () => {
        if (body.mode === 'inherit') {
          server[key] = { tier_wait_seconds: 30, idle_ttl_seconds: 120 };
        } else {
          server[key] = {
            tier_wait_seconds: body.tier_wait_seconds,
            idle_ttl_seconds: body.idle_ttl_seconds,
          };
        }
        return reply(key);
      };
      if (delayPost) {
        delayPost = false;
        return await new Promise((resolve) => { pendingPost = resolve; })
          .then(apply);
      }
      return apply();
    },
  };
  Object.assign(h, methods);
  return h;
}

function reply(key) {
  const values = server[key];
  return {
    ok: true, available: true,
    scope: key === 'global' ? 'global' : 'chat',
    chat_id: key === 'global' ? null : Number(key),
    can_edit: true,
    inherited: false,
    tier_wait_seconds: values.tier_wait_seconds,
    idle_ttl_seconds: values.idle_ttl_seconds,
    defaults: { 'shop.panel.tier_wait_seconds': 30,
                'shop.panel.idle_ttl_seconds': 120 },
  };
}

function assert(condition, message) {
  if (!condition) throw new Error('ASSERT: ' + message);
}

(async () => {
  const h = makeHarness(111);
  await h.loadShopMenuBehavior();
  assert(h.shopMenuBehaviorDraft.chatId === 111, 'initial scope');
  assert(h.shopMenuBehaviorDraft.tier_wait_seconds === 30, 'initial value');

  h.shopMenuBehaviorDraft.tier_wait_seconds = 99;
  h.shopMenuBehaviorDraft.idle_ttl_seconds = 180;
  assert(h.shopMenuBehaviorDirty() === true, 'dirty after edit');

  h.activeChatId = 222;
  await h.loadShopMenuBehavior();
  assert(h.shopMenuBehaviorDraft.chatId === 222, 'switched draft');
  assert(h.shopMenuBehaviorDraft.tier_wait_seconds === 45, 'scope 222 value');
  assert(h.shopMenuBehaviorDirty() === true, 'dirty draft survives switch');

  h.shopMenuBehaviorDraft.tier_wait_seconds = 50;
  await h.shopAdminSaveMenuBehavior();
  assert(h.posts[h.posts.length - 1].chatId === 222, 'save to origin 222');
  assert(h.shopMenuBehaviorDraft.tier_wait_seconds === 50, 'saved 222 value');

  h.activeChatId = 111;
  await h.loadShopMenuBehavior();
  assert(h.shopMenuBehaviorDraft.chatId === 111, 'back to 111');
  assert(h.shopMenuBehaviorDraft.tier_wait_seconds === 99, 'dirty 111 restored');
  await h.shopAdminSaveMenuBehavior();
  assert(h.posts[h.posts.length - 1].chatId === 111, 'save to origin 111');

  // Late response for the previous scope must not overwrite the new scope.
  h.activeChatId = 111;
  pending111 = () => {};
  const slow = h.loadShopMenuBehavior();
  h.activeChatId = 222;
  await h.loadShopMenuBehavior();
  const resolve111 = pending111;
  pending111 = null;
  resolve111();
  await slow;
  assert(h.activeChatId === 222, 'active scope remains 222');
  assert(h.shopMenuBehaviorDraft.chatId === 222,
         'late 111 response did not clobber 222');

  // A save carries the draft's origin even if the active scope changed.
  h.shopMenuBehaviorDraft = {
    chatId: 111, scopeKey: '111',
    tier_wait_seconds: 33, idle_ttl_seconds: 133,
    original: '30|120',
  };
  h.activeChatId = 222;
  await h.shopAdminSaveMenuBehavior();
  assert(h.posts[h.posts.length - 1].chatId === 111,
         'origin-tagged save stays on 111');
  assert(h.shopMenuBehaviorDraft.chatId === 111,
         'save did not retarget the draft');

  // A late save response for 111 must not overwrite the newer 222 view.
  h.activeChatId = 111;
  h.shopMenuBehaviorDraft = {
    chatId: 111, scopeKey: '111',
    tier_wait_seconds: 77, idle_ttl_seconds: 177,
    original: '30|120',
  };
  delayPost = true;
  const saving = h.shopAdminSaveMenuBehavior();
  h.activeChatId = 222;
  await h.loadShopMenuBehavior();
  const resolvePost = pendingPost;
  pendingPost = null;
  resolvePost();
  await saving;
  assert(h.shopMenuBehaviorDraft.chatId === 222,
         'late save did not clobber the newer scope');

  console.log(JSON.stringify({ ok: true, posts: h.posts.length }));
})().catch((err) => {
  console.error(err && err.stack || String(err));
  process.exit(1);
});
"""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_js_menu_behavior_scope_origin_and_epoch():
    result = subprocess.run(
        [NODE, "-e", NODE_SCRIPT], cwd=str(ROOT), capture_output=True,
        text=True, timeout=60)
    assert result.returncode == 0, (result.stdout, result.stderr)
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    assert payload["ok"] is True


def test_dirty_guard_is_in_both_leave_paths():
    src = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    has_unsaved = src.index("hasUnsavedEdits")
    unload = src.index("_bindMemeDraftUnloadGuard: function")
    assert "shopMenuBehaviorDirty" in src[has_unsaved:has_unsaved + 6000]
    assert "shopMenuBehaviorDirty" in src[unload:unload + 3000]
