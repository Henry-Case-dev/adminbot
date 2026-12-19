"""ADMIN-UI-R2-EFFECT-FIDELITY-CORRECTIVE-02 server/static contracts."""
import re

from web.app import _file_hash, _render_index


def test_rendered_index_boot_ghost_heartbeat_and_no_selector():
    index = _render_index()
    assert 'data-boot-ghost' in index
    assert 'boot-splash__ghost' in index
    assert 'boot-splash__ascii' not in index
    assert 'Открываем админку' in index  # visually hidden screen-reader status only
    assert 'nc-top-quality' not in index
    assert 'Качество эффектов' not in index
    assert 'recipe="heartbeat"' in index
    assert 'heartbeatAsciiOpts' in index
    assert 'recipe="uptime-bar"' in index
    assert re.search(r'/static/boot-ghost\.js\?v=[^&"]+&h=' + _file_hash('web/static/boot-ghost.js'), index)
    assert re.search(r'/static/neural/vendor/ascii-rest\.js\?v=[^&"]+&h=' + _file_hash('web/static/neural/vendor/ascii-rest.js'), index)
