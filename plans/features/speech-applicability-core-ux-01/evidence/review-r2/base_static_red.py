import sys, pathlib, traceback
sys.path.insert(0, 'tests')
sys.path.insert(0, '.')
import test_speech_applicability_core_ux as m
base = pathlib.Path(r'C:\Users\main\AppData\Local\Temp\opencode\rev-speech3\index-base.html')
m.INDEX = base.read_text(encoding='utf-8')
m.APP_JS = pathlib.Path(r'C:\Users\main\AppData\Local\Temp\opencode\rev-speech3\app-base.js').read_text(encoding='utf-8')
t = m.TestCoreOnPersonaTab()
for name in ('test_runtime_edition_label_is_not_the_viewed_one',
             'test_speech_loaders_wait_for_chat_context'):
    try:
        getattr(t, name)()
        print('BASE-RED?', name, '-> PASSED (no RED)')
    except AssertionError as e:
        print('BASE-RED', name, '-> FAILED:', str(e).splitlines()[0])
