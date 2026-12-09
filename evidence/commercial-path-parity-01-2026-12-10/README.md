# COMMERCIAL-PATH-PARITY-01 — incident diagnosis and candidate evidence

Owner directive: `plans/owner_inputs/2026-12-10-commercial-path-integrity-law13.md`
§§2–8. Base: `144ab555a2ee5a7baa8d18eec9c4b827d8a9ce86` (2.58.340, deployed).
Deployed-of-record during the diagnosis: `144ab555a` (verified over SSH,
`git rev-parse --short HEAD`), production SQLite `local_database.db` read with
`mode=ro`.

## 1. The observed incident, as stored in production

The 2026-12-09 "free kick" is fully recoverable; it is not a guess.

| Fact | Value |
| --- | --- |
| checkout session | `35e9754682b54fcfb6f4b8fa1216bdcc` (state `purchased`) |
| order | `6a83cb8e84dc2e502ef3014c4765af21` |
| buyer (ordinary member) | `42115912` |
| chat | `-1002661910336` (the main chat; group owner `468142125`) |
| action / target | `kick` / `485008070` (`@queenADD`) |
| proposal text | `кикнуть @queenADD` |
| created / updated (UTC) | 2026-12-09T10:26:35 / 2026-12-09T11:26:39 |
| `list_price_xtr` / `actual_price_xtr` | `0` / `0` |
| `authorization_source` | `zero_price` (`authorization_ref` `zero_price:_Y9ozgZL7iCZEmmJ`) |
| quote `terms.pricing` | `{"mode":"free","source":"chat_action","price_xtr":0,"enabled":true}` |
| saved preview | `Стоимость: Бесплатно`, `price_xtr: 0`, `free: true`, `owner_privilege: false`, confirm button `Подтвердить и оплатить` |
| vote | `0902cacd0f3e4010a0f85ff678f8fec0`, state `rejected`, yes 6 / no 8 |
| order outcome | `cancelled`, `failure_reason=moderation_vote_not_passed`; no kick executed |

So the free authorization **did match the persisted effective configuration**:
an explicit chat-level `shop.moderation.actions.kick.pricing_mode = "free"`,
`price_xtr = 0`. The defect is how that configuration was created and the
contradictory card, not a client/LLM price or a lost runtime value.

## 2. Where that configuration came from

`chat_lore_history` (field `chat_params`, chat `-1002661910336`) shows the
pricing migration writing it, not a deliberate owner price:

* id `332`, 2026-12-06T10:49:57Z, `updated_by=system:shop_pricing_migration`:
  writes `shop.moderation.actions.kick.pricing_mode=free`,
  `price_xtr=0` (and the same for `delete_message`) together with the legacy
  duration grid (`shop.products.moderation.tiers`, all rows `price_xtr=0`).
* id `345`, 2026-12-06T16:00:01Z (same migration actor): the chat tariff grid
  becomes paid (`100 / 250 / 500 / 1000`, indefinite `5000`); the
  action-level free kick is not revisited.
* Later admin saves (e.g. history id `356`, 2026-12-06T20:30Z) only preserve
  the existing keys.

`services/shop_config_migrations.py::_action_legacy_price` priced a fixed-only
action from the legacy product duration grid (`tier_for(default 3600)`). In
production that grid was zero, so the migration froze a *temporary user-mute
tariff* as the kick's own price and stored it as `free`. The result is exactly
the owner's prohibited substitution ("кик по тарифу временного мута") and the
missing-price→0 branch of `_legacy_price()` becoming reachable through the
migration.

Current live values (read-only): global `shop.products.moderation` is
`pricing_mode=free`, `price_xtr=0`, `tiers=null`; the main chat has paid
`shop.products.moderation.tiers` and the explicit free action overrides above.
The admin moderation card already exposes per-action effective price, so the
stored value is visible as "Бесплатно" until the owner changes it.

## 3. Code corrected in this candidate

* `services/shop_catalog.py::_legacy_price`: a duration grid never prices a
  fixed-only action; a missing one-shot price is `action_price_missing`, not 0.
* `services/shop_catalog.py::_inherited_fixed_for_action`: only a positive
  compatible fixed value is inherited. A zero (inactive base or the global
  free default) no longer turns a one-shot action free in a chat that switched
  to its own paid grid. Explicit free stays explicit: action `free`/`fixed 0`,
  product `FIXED 0`, or the agreed `DEFAULT_FREE`/NULL regime.
* `services/shop_config_migrations.py::_action_legacy_price`: resolves the
  action through the same legacy catalog; a duration grid or a missing value
  means `requires_configuration`, never a free/paid snapshot.
* `services/shop_moderation_intake.py::_confirm_claimed`: passes the confirmed
  `expected_price_xtr` and `expected_conflict` to
  `ShopPaymentService.start_purchase` (the final server boundary uses the
  existing `_assert_expected_bid`). A material change raises a typed refusal,
  releases the claim and re-presents the actual offer (`price_changed`).
* `services/shop_moderation_intake.py::_preview`: the confirm button states
  the actual charge (`Подтвердить бесплатно` for any real zero price, not only
  the owner bypass). `handlers/shop_votes.py` uses the same truthful label and
  re-presents the offer on a material change.

No price is set or changed by this candidate; production data is untouched.
No new setting, prompt, classifier, cooldown, budget or parallel authorization
system was added.

Integration note for the owner/DevOps after delivery: once this rule is live,
one-shot actions in a chat that uses its own duration grid need an explicit
per-action price (fixed or free). In the main chat `kick` and `delete_message`
already have explicit `free`; `unmute`, `unban`, `permanent_ban`, `media_allow`
currently have no action-level value and will read as "цена не настроена"
until set in Магазин → Модерация. A product-pricing save in that chat also
requires those explicit values (the existing save-time validation now enforces
it). That is the intended fail-closed result of §5/§6: no one-shot action is
silently priced by a duration tariff or by an inherited global zero.

## 4. Verification

`tests/test_commercial_path_parity_01.py` (16 tests):

* incident root cause: legacy zero grid / missing one-shot price is
  `action_price_missing`, never free; the migration plan writes no kick price;
* paid chat + inherited global 0 / inactive base 0: kick unavailable, mute
  tariff unchanged;
* explicit paid action price is STARS at that price; explicit action
  free/fixed 0, product FIXED 0 and `DEFAULT_FREE` still free;
* owner bypass waives payment only (disabled product still blocked); a chat
  admin title is not owner privilege;
* chat-scope `global_action` stays inheritance and survives a stored
  `inherit`;
* wrong confirmed price refused before any order/invoice;
* full simulated path: natural request -> kick target -> fixed 200 ★ offer ->
  confirm -> STARS invoice -> no vote/Telegram effect before payment ->
  payment -> published vote -> yes majority -> real kick (ban+unban) and
  delivered order; `expected_price_xtr` observed at the boundary;
* material change at the boundary re-presents the offer (`price_changed`)
  with no order/invoice;
* intentionally free kick: no invoice, `ZERO_PRICE`, truthful free button.

Focused suites: all shop/moderation/vote/commercial tests +
`test_own_bot_identity_and_natural_offer.py` + `test_param_catalog.py`:
**1772 passed** (18 warnings, 3:47) on the candidate.

The only fixture change outside the new file is
`tests/test_shop_editable_preview_2026_12_04.py`: its legacy fixture priced a
one-shot action from the duration grid, which the corrected contract now
refuses. The fixture gives `kick`/`delete_message` their own explicit fixed
price; the test still checks the editable-card behavior, not pricing.

Baseline check: `tests/test_voting_engine_electorate_removal.py` run **alone**
on base `144ab555a` fails the same two order-dependent control-text tests
(`test_new_preview_and_control_have_no_quorum_text`,
`test_legacy_document_new_publication_uses_single_rule_control`); they pass in
the combined ordering on both base and candidate. They are pre-existing
test-isolation debt, unrelated to this diff.

## 5. Not claimed

Production data still carries the historical migration's explicit free kick.
Changing it is an owner configuration decision (Магазин → Модерация → Кик):
setting a real fixed price or explicit free. This candidate prevents that
class from recurring and makes the card truthful; it does not rewrite stored
commercial values. Live/deployed acceptance is the separate A–K regression and
Law 13 epic-acceptance task.
