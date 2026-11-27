import re, pathlib
h = pathlib.Path('web/index.html').read_text(encoding='utf-8')
i = h.index('data-speech-persona')
s = h.rindex('<section', 0, i)
j = h.index('</section>', i)
sec = h[s:j]
print('persona_section_len', len(sec))
print('core_editor_pos', sec.index('id="speech-core-editor"'))
for m in re.finditer(r'<!-- [^>]*?(Блок \d[^>]*?) -->', sec):
    print('BLOCK', re.sub(r'\s+', ' ', m.group(1)).strip())
print('legacy_banner', 'personaLegacyCharacterText()' in sec)
print('overrides_binding', 'personaDraft.system_prompt_overrides' in sec)
print('textareas', sec.count('<textarea'))
