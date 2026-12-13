/* Neural Console — Vue components for the Adminbot admin UI prototype.
 *
 * Lives inside the existing Vue 3 application: real routes, real chat scope,
 * real config items and the existing save API. Opt-in with `?ui=neural` on
 * `#/` and `#/ai/llm`; every other route keeps the current admin untouched.
 */
(function (root) {
  'use strict';

  var Vue = root.Vue;
  if (!Vue) return;

  function fmtTime(iso) {
    if (!iso) return '—';
    try {
      return new Date(iso).toLocaleTimeString('ru-RU', {
        hour: '2-digit', minute: '2-digit', second: '2-digit'
      });
    } catch (e) { return '—'; }
  }
  function fmtDate(iso) {
    if (!iso) return '—';
    try {
      return new Date(iso).toLocaleString('ru-RU', {
        day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'
      });
    } catch (e) { return '—'; }
  }
  function num(v, digits) {
    if (v == null || !Number.isFinite(Number(v))) return null;
    return Number(v).toFixed(digits == null ? 0 : digits);
  }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  var CATEGORY_LABELS = {
    format: 'Оформление',
    behavior: 'Поведение',
    limits: 'Ограничения',
    flags: 'Модули',
    temporal: 'Время',
    prompts: 'Промпты',
    content: 'Справка',
    access: 'Доступы'
  };
  var CATEGORY_ORDER = [
    'format', 'behavior', 'limits', 'flags', 'temporal', 'prompts',
    'content', 'access'
  ];

  // ── structural frame ─────────────────────────────────────────────────────
  var NeuralFrame = {
    name: 'NeuralFrame',
    props: {
      variant: { type: String, default: 'wide' },
      state: { type: String, default: 'normal' },
      title: { type: String, default: '' },
      titleDark: { type: Boolean, default: false }
    },
    template: [
      '<section class="nc-frame" ref="frame"',
      '         :data-variant="variant" :data-state="state">',
      '  <svg class="nc-geometry" aria-hidden="true" focusable="false"',
      '       preserveAspectRatio="none">',
      '    <path data-part="inner"></path>',
      '    <path data-part="topBand"></path>',
      '    <path data-part="bottomBand"></path>',
      '  </svg>',
      '  <h2 v-if="title" class="nc-frame__title"',
      '      :class="{ \'nc-frame__title--dark\': titleDark }">{{ title }}</h2>',
      '  <div v-if="$slots.actions" class="nc-frame__actions"><slot name="actions"></slot></div>',
      '  <div class="nc-frame__content"><slot></slot></div>',
      '</section>'
    ].join('\n'),
    mounted: function () { this.attach(); },
    beforeUnmount: function () {
      if (this._detach) this._detach();
    },
    watch: {
      variant: function () { this.attach(); }
    },
    methods: {
      attach: function () {
        var self = this;
        if (this._detach) this._detach();
        this.$nextTick(function () {
          if (!window.NeuralFrame || !self.$refs.frame) return;
          self._detach = window.NeuralFrame.attachFrame(self.$refs.frame);
        });
      }
    }
  };

  // ── accessible select with a particle trajectory ─────────────────────────
  var NeuralSelect = {
    name: 'NeuralSelect',
    props: {
      modelValue: { default: null },
      options: { type: Array, default: function () { return []; } },
      label: { type: String, default: '' },
      placeholder: { type: String, default: 'Не выбрано' },
      disabled: { type: Boolean, default: false },
      ariaLabel: { type: String, default: '' }
    },
    emits: ['update:modelValue', 'change'],
    data: function () {
      return {
        open: false,
        activeIndex: -1,
        menuStyle: {},
        uid: 'nc-sel-' + Math.random().toString(36).slice(2, 8)
      };
    },
    computed: {
      selected: function () {
        var v = this.modelValue;
        for (var i = 0; i < this.options.length; i++) {
          if (String(this.options[i].value) === String(v)) return this.options[i];
        }
        return null;
      },
      selectedLabel: function () {
        return this.selected ? this.selected.label : this.placeholder;
      }
    },
    mounted: function () {
      this._onDocDown = this.onDocDown.bind(this);
      this._onKey = this.onKey.bind(this);
      this._onWin = this.close.bind(this);
      window.addEventListener('hashchange', this._onWin);
    },
    beforeUnmount: function () {
      document.removeEventListener('mousedown', this._onDocDown, true);
      document.removeEventListener('keydown', this._onKey);
      window.removeEventListener('resize', this._onWin);
      window.removeEventListener('scroll', this._onWin, true);
      window.removeEventListener('hashchange', this._onWin);
    },
    methods: {
      trigger: function () { return this.$refs.trigger; },
      triggerRect: function () {
        var el = this.trigger();
        return el ? el.getBoundingClientRect() : null;
      },
      scene: function () {
        return this.$root && this.$root.__neuralScene;
      },
      toggle: function () {
        if (this.disabled) return;
        if (this.open) this.close(); else this.openMenu();
      },
      openMenu: function () {
        if (this.disabled || this.open) return;
        this.open = true;
        this.activeIndex = Math.max(0, this.options.findIndex(function (o) {
          return String(o.value) === String(this.modelValue);
        }, this));
        var self = this;
        this.$nextTick(function () {
          self.placeMenu();
          var sc = self.scene();
          var tr = self.$refs.trigger;
          var menu = self.$refs.menu;
          if (sc && tr && menu) {
            sc.selectBurst(tr.getBoundingClientRect(), menu.getBoundingClientRect(), 'open');
          }
          document.addEventListener('mousedown', self._onDocDown, true);
          document.addEventListener('keydown', self._onKey);
          window.addEventListener('resize', self._onWin);
          window.addEventListener('scroll', self._onWin, true);
        });
      },
      placeMenu: function () {
        var tr = this.$refs.trigger;
        var menu = this.$refs.menu;
        if (!tr || !menu) return;
        var r = tr.getBoundingClientRect();
        var width = Math.max(220, Math.min(360, r.width + 60));
        var h = Math.min(320, this.options.length * 40 + 8);
        var spaceBelow = window.innerHeight - r.bottom;
        var top = spaceBelow > h + 8 ? r.bottom + 4 : Math.max(8, r.top - h - 4);
        var left = clamp(r.left, 8, window.innerWidth - width - 8);
        this.menuStyle = {
          top: Math.round(top) + 'px',
          left: Math.round(left) + 'px',
          width: Math.round(width) + 'px',
          maxHeight: Math.round(Math.min(320, window.innerHeight - 16)) + 'px'
        };
      },
      close: function () {
        if (!this.open) return;
        this.open = false;
        document.removeEventListener('mousedown', this._onDocDown, true);
        document.removeEventListener('keydown', this._onKey);
        window.removeEventListener('resize', this._onWin);
        window.removeEventListener('scroll', this._onWin, true);
        var el = this.$refs.trigger;
        if (el) el.focus();
      },
      onDocDown: function (e) {
        if (!this.open) return;
        var menu = this.$refs.menu;
        var tr = this.$refs.trigger;
        if ((menu && menu.contains(e.target)) || (tr && tr.contains(e.target))) return;
        this.close();
      },
      choose: function (opt, idx) {
        if (!opt || opt.disabled) return;
        var sc = this.scene();
        var tr = this.$refs.trigger;
        var menu = this.$refs.menu;
        if (sc && tr && menu) {
          sc.selectBurst(menu.getBoundingClientRect(),
                         tr.getBoundingClientRect(), 'close');
        }
        this.$emit('update:modelValue', opt.value);
        this.$emit('change', opt.value);
        this.close();
      },
      move: function (dir) {
        if (!this.options.length) return;
        var i = this.activeIndex;
        for (var n = 0; n < this.options.length; n++) {
          i = (i + dir + this.options.length) % this.options.length;
          if (!this.options[i].disabled) { this.activeIndex = i; return; }
        }
      },
      onKey: function (e) {
        if (e.key === 'Escape') {
          e.preventDefault();
          this.close();
          return;
        }
        if (!this.open) {
          // Enter/Space are native button clicks; only arrows need handling.
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            if (e.target === this.trigger()) {
              e.preventDefault();
              this.openMenu();
            }
          }
          return;
        }
        if (e.key === 'ArrowDown') { e.preventDefault(); this.move(1); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); this.move(-1); }
        else if (e.key === 'Home') { e.preventDefault(); this.activeIndex = 0; }
        else if (e.key === 'End') {
          e.preventDefault();
          this.activeIndex = this.options.length - 1;
        } else if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          this.choose(this.options[this.activeIndex], this.activeIndex);
        } else if (e.key === 'Tab') {
          this.close();
        }
      }
    },
    template: [
      '<div class="nc-select">',
      '  <span v-if="label" class="nc-select__label">{{ label }}</span>',
      '  <button type="button" ref="trigger" class="nc-select-trigger"',
      '          role="combobox" :id="uid"',
      '          :aria-label="ariaLabel || label || placeholder"',
      '          :aria-expanded="open ? \'true\' : \'false\'"',
      '          :aria-activedescendant="open && activeIndex >= 0 ? uid + \'-\' + activeIndex : null"',
      '          aria-haspopup="listbox" :disabled="disabled"',
      '          @click="toggle" @keydown="onKey">',
      '    <span>{{ selectedLabel }}</span><b aria-hidden="true">▾</b>',
      '  </button>',
      '  <Teleport to="body">',
      '    <ul v-if="open" ref="menu" class="nc-select-menu" role="listbox"',
      '        :aria-labelledby="uid" :style="menuStyle">',
      '      <li v-for="(opt, i) in options" :key="String(opt.value)"',
      '          :id="uid + \'-\' + i" role="option"',
      '          :aria-selected="String(opt.value) === String(modelValue)"',
      '          :class="{ \'is-active\': i === activeIndex, \'is-disabled\': opt.disabled }"',
      '          @mousedown.prevent="choose(opt, i)"',
      '          @mouseenter="activeIndex = i">',
      '        <span>{{ opt.label }}</span>',
      '        <span v-if="opt.hint" class="nc-select-menu__hint">{{ opt.hint }}</span>',
      '      </li>',
      '    </ul>',
      '  </Teleport>',
      '</div>'
    ].join('\n')
  };

  // ── main prototype console ───────────────────────────────────────────────
  var NeuralConsole = {
    name: 'NeuralConsole',
    components: { NeuralFrame: NeuralFrame, NeuralSelect: NeuralSelect },
    data: function () {
      return {
        hashTick: 0,
        hash: '',
        quality: 'auto',
        vhs: true,
        scene: null,
        sceneError: '',
        drawer: false,
        category: 'format',
        drafts: {},
        base: {},
        dirtyKeys: {},
        saving: false,
        saveState: { state: 'idle', text: '' },
        modal: null,
        pendingChat: undefined,
        pendingRoute: '',
        stats: null,
        statsTimer: null
      };
    },
    computed: {
      route: function () {
        // Hash is the single route source; reading the root's normalized value
        // here briefly lagged behind a click and could tear the scene down.
        var r = String(window.location.hash || '#/');
        this.hashTick;
        r = r.split('?')[0];
        if (r === '' || r === '#') r = '#/';
        return r;
      },
      active: function () {
        this.hashTick;
        var q = '';
        try { q = new URLSearchParams(window.location.search).get('ui') || ''; }
        catch (e) { q = ''; }
        if (q !== 'neural') return false;
        return this.isHome || this.isSettings;
      },
      isHome: function () { return this.route === '#/' || this.route === '#/status/graph'; },
      isSettings: function () {
        return this.route === '#/ai/llm' || this.route === '#/ai';
      },
      categoryTitle: function () {
        var found = this.categories.find(function (c) {
          return c.id === this.category;
        }, this);
        return found ? found.label : 'Настройки';
      },
      pageTitle: function () {
        if (this.isSettings) return 'Настройки';
        return 'Статус';
      },
      statusData: function () { return this.$root.statusData || null; },
      statusError: function () { return this.$root.statusError || ''; },
      bot: function () { return (this.statusData && this.statusData.bot) || {}; },
      server: function () { return (this.statusData && this.statusData.server) || {}; },
      llm: function () { return (this.statusData && this.statusData.llm) || []; },
      chats: function () { return this.$root.accessChats || []; },
      chatId: function () { return this.$root.activeChatId == null ? null : this.$root.activeChatId; },
      chatTitle: function () { return this.$root.activeChatTitle || 'Весь бот'; },
      chatOptions: function () {
        var out = [{ value: null, label: 'Весь бот', hint: 'Глобально' }];
        this.chats.forEach(function (c) {
          out.push({
            value: c.chat_id,
            label: c.title || ('Чат ' + c.chat_id),
            hint: c.is_dm ? 'ЛС' : ''
          });
        });
        return out;
      },
      qualityOptions: function () {
        return [
          { value: 'auto', label: 'Авто' },
          { value: 'full', label: 'Полные эффекты' },
          { value: 'light', label: 'Лёгкие эффекты' },
          { value: 'off', label: 'Без анимаций' }
        ];
      },
      version: function () { return this.bot.version || '—'; },
      uptime: function () {
        if (typeof this.$root.humanizeUptime === 'function') {
          return this.$root.humanizeUptime(this.bot.uptime_seconds);
        }
        return '—';
      },
      errorCount: function () { return this.$root.logErrorCount; },
      warnCount: function () { return this.$root.logWarnCount; },
      cpu: function () { return num(this.server.cpu_percent, 1); },
      ram: function () { return num(this.server.memory && this.server.memory.percent, 0); },
      disk: function () { return num(this.server.disk && this.server.disk.percent, 0); },
      memUsed: function () {
        var m = this.server.memory;
        if (!m || !m.total) return '—';
        return (m.used / 1024 ** 3).toFixed(1) + ' / ' + (m.total / 1024 ** 3).toFixed(0) + ' ГБ';
      },
      diskUsed: function () {
        var d = this.server.disk;
        if (!d || !d.total) return '—';
        return (d.used / 1024 ** 3).toFixed(0) + ' / ' + (d.total / 1024 ** 3).toFixed(0) + ' ГБ';
      },
      problem: function () {
        if (this.statusError) return this.statusError;
        var self = this;
        var bad = this.llm.filter(function (x) {
          return x && x.health && (x.health.status === 'error' ||
            x.health.status === 'timeout' || x.health.status === 'unreachable');
        });
        if (bad.length) {
          return bad.map(function (x) {
            return (x.module_title || x.module_id || x.provider) + ': ' +
              (x.health && x.health.status);
          }).join('; ');
        }
        if (Number(this.disk) >= 90) return 'Диск занят на ' + this.disk + '%';
        if (Number(this.ram) >= 92) return 'Память занята на ' + this.ram + '%';
        return '';
      },
      stateLabel: function () {
        var s = this.bot.state;
        return {
          polling: 'Опрос Telegram',
          running: 'Работает',
          stopping: 'Остановка',
          stopped: 'Остановлен',
          starting: 'Запуск'
        }[s] || (s || 'Состояние неизвестно');
      },
      availability: function () {
        var u = this.statusData && this.statusData.uptime;
        var buckets = (u && u.buckets) || [];
        return buckets.slice(-288).map(function (b) {
          return { up: b.status === 'up', ts: b.ts };
        });
      },
      keySpark: function () {
        var kh = this.$root.keyHistory;
        var p = kh && kh.providers && kh.providers[0];
        var samples = (p && p.samples) || [];
        if (!samples.length || !window.NeuralASCII) return null;
        var vals = samples.slice(-40).map(function (x) {
          return x.ok ? 1 : 0;
        });
        return window.NeuralASCII.sparkline(vals, { width: 40, min: 0, max: 1 });
      },
      keySparkLabel: function () {
        var kh = this.$root.keyHistory;
        var p = kh && kh.providers && kh.providers[0];
        if (!p) return 'Нет данных';
        var s = p.samples || [];
        var ok = 0;
        s.forEach(function (x) { if (x.ok) ok++; });
        return (p.module_title || p.module_id) + ': ' + ok + ' из ' + s.length;
      },
      availabilityCounts: function () {
        var up = 0, down = 0;
        this.availability.forEach(function (b) { b.up ? up++ : down++; });
        return { up: up, down: down, total: up + down };
      },
      errorsLabel: function () {
        var n = this.bot.errors_total;
        if (n == null) return '—';
        var forms = ['ошибка', 'ошибки', 'ошибок'];
        var a = Math.abs(n) % 100, b = a % 10;
        var word = (a > 10 && a < 20) ? forms[2] : (b === 1 ? forms[0] : (b >= 2 && b <= 4 ? forms[1] : forms[2]));
        return n + ' ' + word + ' с запуска';
      },
      intentFunnel: function () {
        var i = this.statusData && this.statusData.intents;
        return (i && i.module && i.module.funnel) || null;
      },
      heartbeatText: function () {
        var i = this.statusData && this.statusData.intents;
        var hb = i && i.module && i.module.heartbeat;
        return hb && hb.last_tick ? fmtDate(hb.last_tick.ts) : '—';
      },
      lastAction: function () {
        var i = this.statusData && this.statusData.intents;
        return (i && i.last_action) || null;
      },
      lastActionText: function () {
        if (!this.lastAction) return '—';
        var ev = this.lastAction.event;
        var map = {
          published: 'опубликовано', sent: 'отправлено', skipped: 'пропущено',
          cancelled: 'отменено', blocked: 'заблокировано', failed: 'ошибка',
          due: 'ожидает', created: 'создано', deferred: 'отложено'
        };
        return map[ev] || 'состояние обновлено';
      },
      contextInfo: function () {
        return (this.statusData && this.statusData.context) || null;
      },
      contextPercent: function () {
        var c = this.contextInfo;
        if (!c || c.used == null || !c.limit) return null;
        return Math.round(c.used / c.limit * 100);
      },
      contextText: function () {
        var c = this.contextInfo;
        if (!c || c.used == null) return '—';
        if (c.unlimited) return c.used + ' токенов, без лимита';
        return c.used + ' / ' + (c.limit == null ? '—' : c.limit) + ' токенов';
      },
      lastChecked: function () {
        var u = this.statusData && this.statusData.uptime;
        return fmtTime(u && u.generated_at);
      },
      logs: function () {
        var rows = (this.$root.logs || []).slice(0, 4);
        return rows;
      },
      logsLoading: function () { return !!this.$root.logsLoading; },
      settingsItems: function () {
        var items = (this.$root.configItems || []).filter(function (it) {
          return it && it.key && CATEGORY_LABELS[it.category] &&
            it.widget !== 'keyvalue' && it.widget !== 'list' &&
            it.type !== 'json';
        });
        return items;
      },
      categories: function () {
        var map = {};
        this.settingsItems.forEach(function (it) {
          if (!map[it.category]) map[it.category] = 0;
          map[it.category]++;
        });
        var order = CATEGORY_ORDER.filter(function (id) { return map[id]; });
        Object.keys(map).forEach(function (id) {
          if (order.indexOf(id) < 0) order.push(id);
        });
        return order.map(function (id) {
          return { id: id, label: CATEGORY_LABELS[id] || id, count: map[id] };
        });
      },
      categoryItems: function () {
        var cat = this.category;
        return this.settingsItems.filter(function (it) { return it.category === cat; });
      },
      dirtyItems: function () {
        var self = this;
        return this.settingsItems.filter(function (it) {
          return self.dirtyKeys[it.key];
        }).map(function (it) {
          return Object.assign({}, it, { value: self.drafts[it.key] });
        });
      },
      dirtyCount: function () { return this.dirtyItems.length; },
      scopeGlobal: function () { return this.chatId == null; },
      scopeLabel: function () { return this.scopeGlobal ? 'Весь бот' : this.chatTitle; },
      configLoading: function () { return !!this.$root.configLoading; },
      configError: function () { return this.$root.configError || ''; },
      saveText: function () {
        if (this.saving) return 'Сохраняем изменения';
        if (this.saveState.state === 'ok') return this.saveState.text;
        if (this.saveState.state === 'error') return this.saveState.text;
        if (this.dirtyCount) return 'Не сохранено: ' + this.dirtyCount;
        return 'Все изменения сохранены';
      },
      statusLine: function () {
        if (this.problem) return 'Есть проблема';
        if (this.statusError) return 'Статус недоступен';
        return this.bot.state === 'polling' ? 'Работает' : this.stateLabel;
      },
      sceneBackend: function () {
        return this.stats ? (this.stats.webgl2 ? 'WebGL2' : 'Canvas2D') : '—';
      },
      sceneQuality: function () {
        if (this.stats && this.stats.effective === 'off') return 'без анимаций';
        if (this.stats && this.stats.effective === 'light') return 'лёгкий';
        return 'полный';
      },
      frameMs: function () {
        return this.stats && this.stats.p95Ms ? this.stats.p95Ms.toFixed(1) + ' мс' : '—';
      }
    },
    watch: {
      active: function (v) { v ? this.activate() : this.deactivate(); },
      quality: function (v) { this.applyQuality(v); },
      vhs: function (v) {
        try { localStorage.setItem('neural.vhs', v ? '1' : '0'); } catch (e) {}
        if (this.scene) this.scene.setVhs(v);
      },
      route: function () {
        this.drawer = false;
        var self = this;
        this.$nextTick(function () {
          if (!self.active) return;
          self.attachParticles();
          if (self.scene && self.scene.attachBrain) self.scene.attachBrain();
          self.revealMain();
          if (self.$refs.main) self.$refs.main.scrollTop = 0;
        });
      },
      categories: function (list) {
        if (!list.length) return;
        var found = list.some(function (c) { return c.id === this.category; }, this);
        if (!found) this.category = list[0].id;
      },
      modal: function (v) {
        var self = this;
        if (!v) {
          document.removeEventListener('keydown', this._modalKey, true);
          return;
        }
        this._modalReturnFocus = document.activeElement;
        if (this._modalKey) document.removeEventListener('keydown', this._modalKey, true);
        this.$nextTick(function () {
          var box = self.$refs.modalBox;
          var first = box && box.querySelector('button');
          if (first) first.focus();
          self._modalKey = function (e) {
            if (e.key === 'Escape') {
              e.preventDefault();
              self.modalStay();
              return;
            }
            if (e.key !== 'Tab' || !box) return;
            var f = box.querySelectorAll('button, [href], input, select, textarea');
            if (!f.length) return;
            var firstEl = f[0], lastEl = f[f.length - 1];
            if (e.shiftKey && document.activeElement === firstEl) {
              e.preventDefault(); lastEl.focus();
            } else if (!e.shiftKey && document.activeElement === lastEl) {
              e.preventDefault(); firstEl.focus();
            }
          };
          document.addEventListener('keydown', self._modalKey, true);
        });
      },
      configItemsVersion: function () { this.syncDrafts(); },
      settingsItems: function () {
        if (!Object.keys(this.base).length) this.syncDrafts();
      }
    },
    created: function () {
      try {
        var q = localStorage.getItem('neural.quality');
        if (q) this.quality = q;
        var v = localStorage.getItem('neural.vhs');
        if (v != null) this.vhs = v === '1';
      } catch (e) {}
    },
    mounted: function () {
      var self = this;
      this.hash = window.location.hash;
      this._onHash = function () {
        self.hash = window.location.hash;
        self.hashTick++;
        setTimeout(function () { self.hashTick++; }, 30);
      };
      window.addEventListener('hashchange', this._onHash);
      if (this.active) this.activate();
      this._onResize = function () { self.measure(); };
      window.addEventListener('resize', this._onResize);
    },
    beforeUnmount: function () {
      window.removeEventListener('hashchange', this._onHash);
      window.removeEventListener('resize', this._onResize);
      if (this.statsTimer) clearInterval(this.statsTimer);
      this.deactivate();
    },
    methods: {
      computeConfigVersion: function () {
        return this.$root && this.$root.configVersion != null
          ? this.$root.configVersion : 0;
      },
      activate: function () {
        if (!this.active) return;
        if (this.scene && this.scene.root) {
          this.attachParticles();
          if (this.scene.attachBrain) this.scene.attachBrain();
          return;
        }
        document.documentElement.setAttribute('data-neural-ui', '1');
        this.stopLegacyVisuals();
        if (this.$root.loadStatus) this.$root.loadStatus();
        if (this.activeTabNeedsLogs()) this.$root.loadLogs();
        var self = this;
        this.$nextTick(function () {
          if (!self.active) return;
          if (!window.NeuralScene) {
            self.sceneError = 'Модуль сцены не загрузился';
            return;
          }
          try {
            self.scene = window.NeuralScene.create(self.$refs.root);
            self.$root.__neuralScene = self.scene;
            self.scene.setQuality(self.quality);
            self.scene.setVhs(self.vhs);
            self.attachParticles();
            self.revealMain();
            self.measure();
            self.statsTimer = setInterval(function () {
              if (window.NeuralScene) self.stats = window.NeuralScene.stats();
            }, 900);
          } catch (e) {
            self.sceneError = (e && e.message) || 'Сцена недоступна';
          }
        });
      },
      activeTabNeedsLogs: function () { return true; },
      deactivate: function () {
        this.modal = null;
        this.pendingChat = undefined;
        this.pendingRoute = '';
        this.drawer = false;
        document.documentElement.removeAttribute('data-neural-ui');
        if (this.statsTimer) { clearInterval(this.statsTimer); this.statsTimer = null; }
        if (this.scene) {
          try { this.scene.dispose(); } catch (e) {}
          this.scene = null;
          this.$root.__neuralScene = null;
        }
        if (this.$root.setBgPaused) this.$root.setBgPaused(false);
        if (this.$root._syncBgLayer) {
          try { this.$root._syncBgLayer(); } catch (e) {}
        }
      },
      stopLegacyVisuals: function () {
        try {
          if (window.__PolygonBackground && window.__PolygonBackground.stop) {
            window.__PolygonBackground.stop();
          }
          if (window.__AuroraFlowLegacy && window.__AuroraFlowLegacy.stop) {
            window.__AuroraFlowLegacy.stop();
          }
          if (window.__LiquidGlass && window.__LiquidGlass.sync) {
            window.__LiquidGlass.sync(false);
          }
        } catch (e) { /* no-op */ }
        var de = document.documentElement;
        de.classList.remove('polygon-bg', 'aurora-flow-v2', 'bg-wash-legacy');
        if (this.$root.setBgPaused) this.$root.setBgPaused(true);
      },
      applyQuality: function (q) {
        try { localStorage.setItem('neural.quality', q); } catch (e) {}
        if (this.scene) this.scene.setQuality(q);
      },
      attachParticles: function () {
        var self = this;
        if (!this.scene || !this.$refs.main) return;
        this.$nextTick(function () {
          var els = self.$refs.main.querySelectorAll('[data-particle-scroll]');
          self.scene.attachScroll(els);
        });
      },
      revealMain: function () {
        var self = this;
        if (!this.scene || !this.$refs.main) return;
        this.$nextTick(function () {
          var el = self.$refs.main.querySelector('.nc-frame');
          if (el) self.scene.reveal(el, { from: 'top' });
        });
      },
      measure: function () {
        if (this.scene) this.scene._resize && this.scene._resize();
      },
      navigate: function (route) {
        if (this.dirtyCount) {
          this.pendingRoute = route;
          this.modal = 'route';
          return;
        }
        this.go(route);
      },
      go: function (route) {
        this.drawer = false;
        try { window.location.hash = route; } catch (e) {}
      },
      selectChat: function (v) {
        if (String(v) === String(this.chatId)) return;
        if (this.dirtyCount) {
          this.pendingChat = v;
          this.modal = 'chat';
          return;
        }
        this.applyChat(v);
      },
      applyChat: function (v) {
        if (typeof this.$root.setActiveChat === 'function') {
          this.$root.setActiveChat(v == null ? null : Number(v));
        }
        this.drafts = {};
        this.base = {};
        this.dirtyKeys = {};
        this.saveState = { state: 'idle', text: '' };
      },
      modalStay: function () {
        this.modal = null;
        var back = this._modalReturnFocus;
        if (back && back.focus) { try { back.focus(); } catch (e) {} }
        this.pendingChat = undefined;
        this.pendingRoute = '';
      },
      modalDiscard: function () {
        var chat = this.pendingChat;
        var route = this.pendingRoute;
        this.drafts = Object.assign({}, this.base);
        this.dirtyKeys = {};
        this.saveState = { state: 'idle', text: '' };
        this.modal = null;
        var back = this._modalReturnFocus;
        if (back && back.focus) { try { back.focus(); } catch (e) {} }
        if (route) { this.pendingRoute = ''; this.go(route); }
        if (chat !== undefined) {
          this.pendingChat = undefined;
          this.applyChat(chat);
        }
      },
      modalSave: async function () {
        var chat = this.pendingChat;
        var route = this.pendingRoute;
        var ok = await this.save();
        if (!ok) return;
        this.modal = null;
        var back = this._modalReturnFocus;
        if (back && back.focus) { try { back.focus(); } catch (e) {} }
        if (route) { this.pendingRoute = ''; this.go(route); }
        if (chat !== undefined) {
          this.pendingChat = undefined;
          this.applyChat(chat);
        }
      },
      exit: function () {
        this.deactivate();
        try {
          var url = new URL(window.location.href);
          url.searchParams.delete('ui');
          history.replaceState(null, '', url.pathname + url.search + url.hash);
        } catch (e) { /* no-op */ }
        this.hashTick++;
      },
      openLegacy: function (route) {
        this.exit();
        this.go(route);
      },
      configItemsVersion: function () { return this.computeConfigVersion(); },
      syncDrafts: function () {
        var base = {};
        var self = this;
        this.settingsItems.forEach(function (it) {
          base[it.key] = it.value;
        });
        var drafts = Object.assign({}, base);
        Object.keys(this.dirtyKeys).forEach(function (k) {
          if (Object.prototype.hasOwnProperty.call(self.drafts, k)) {
            drafts[k] = self.drafts[k];
          }
        });
        this.base = base;
        this.drafts = drafts;
      },
      fieldValue: function (item) {
        return Object.prototype.hasOwnProperty.call(this.drafts, item.key)
          ? this.drafts[item.key] : item.value;
      },
      setField: function (item, value) {
        this.drafts = Object.assign({}, this.drafts, { [item.key]: value });
        this.dirtyKeys = Object.assign({}, this.dirtyKeys, { [item.key]: true });
        this.saveState = { state: 'idle', text: '' };
      },
      resetDrafts: function () {
        this.drafts = Object.assign({}, this.base);
        this.dirtyKeys = {};
        this.saveState = { state: 'idle', text: '' };
      },
      save: async function () {
        if (this.saving || !this.dirtyCount) return false;
        if (typeof this.$root.persistItems !== 'function') {
          this.saveState = { state: 'error', text: 'Сохранение недоступно' };
          return false;
        }
        this.saving = true;
        this.saveState = { state: 'saving', text: 'Сохраняем изменения' };
        var items = this.dirtyItems.map(function (it) {
          return {
            key: it.key, value: it.value, type: it.type,
            per_chat: it.per_chat !== false
          };
        });
        var self = this;
        try {
          var res = await this.$root.persistItems(items, {
            operationId: 'nc-' + Date.now()
          });
          var saved = (res && res.saved) || [];
          var failed = (res && res.failed) || [];
          var nextDirty = Object.assign({}, this.dirtyKeys);
          saved.forEach(function (k) { delete nextDirty[k]; });
          this.dirtyKeys = nextDirty;
          var nextBase = Object.assign({}, this.base);
          saved.forEach(function (k) {
            if (Object.prototype.hasOwnProperty.call(self.drafts, k)) {
              nextBase[k] = self.drafts[k];
            }
          });
          this.base = nextBase;
          if (failed.length) {
            this.saveState = {
              state: 'error',
              text: 'Не сохранено: ' + failed.map(function (f) {
                return f.key + (f.reason ? ' (' + f.reason + ')' : '');
              }).join(', ')
            };
            return false;
          }
          this.saveState = { state: 'ok', text: 'Сохранено: ' + saved.length };
          return saved.length > 0;
        } catch (e) {
          this.saveState = {
            state: 'error',
            text: 'Не удалось сохранить: ' + ((e && e.message) || 'ошибка сети')
          };
          return false;
        } finally {
          this.saving = false;
        }
      },
      controlType: function (item) {
        if (item.type === 'bool') return 'bool';
        if (item.type === 'int' || item.type === 'float') return 'number';
        if (/quiet_hours_(start|end)$/.test(item.key)) return 'time';
        if (item.category === 'prompts' || String(item.value || '').length > 150) {
          return 'textarea';
        }
        return 'text';
      },
      inputValue: function (item, e) {
        var v = e.target.value;
        if (item.type === 'int') {
          var n = parseInt(v, 10);
          this.setField(item, isFinite(n) ? n : '');
        } else if (item.type === 'float') {
          var f = parseFloat(v);
          this.setField(item, isFinite(f) ? f : '');
        } else {
          this.setField(item, v);
        }
      },
      boolValue: function (item, e) {
        this.setField(item, !!e.target.checked);
      },
      fmt: fmtDate,
      seg: function (percent, n) {
        var p = Number(percent);
        if (!Number.isFinite(p)) return [];
        var filled = Math.round(clamp(p, 0, 100) / 100 * (n || 18));
        var out = [];
        for (var i = 0; i < (n || 18); i++) out.push(i < filled);
        return out;
      },
      availTitle: function () {
        var c = this.availabilityCounts;
        if (!c.total) return 'Нет данных';
        return 'Доступно ' + c.up + ' из ' + c.total + ' проверок';
      },
      healthText: function (h) {
        if (!h) return 'нет данных';
        return {
          ok: 'доступен', timeout: 'таймаут', error: 'ошибка',
          unreachable: 'недоступен', not_configured: 'не настроен'
        }[h.status] || h.status;
      },
      healthOk: function (h) {
        return !!(h && h.ok);
      },
      openShop: function () { this.navigate('#/shop'); },
      openOversight: function () { this.navigate('#/oversight'); },
      openAccess: function () { this.navigate('#/access'); },
      openModules: function () { this.navigate('#/modules'); },
      openMemory: function () { this.navigate('#/memory'); },
      openHow: function () { this.navigate('#/how'); },
      openPermsoc: function () { this.navigate('#/permsoc'); },
      refreshStatus: function () {
        if (this.$root.loadStatus) this.$root.loadStatus();
        if (this.$root.loadLogs) this.$root.loadLogs();
      },
      reloadConfig: function () {
        if (this.$root.loadConfig) this.$root.loadConfig();
        this.resetDrafts();
      }
    },
    template: [
      '<div v-show="active" class="neural-console" ref="root"',
      '     :data-quality="quality"',
      '     :data-vhs="vhs && quality !== \'off\' ? \'on\' : \'off\'">',
      '  <div class="nc-bg" aria-hidden="true"><canvas data-neural-bg></canvas></div>',
      '  <div class="nc-vhs" aria-hidden="true"><span class="nc-vhs__track"></span></div>',
      '  <header class="nc-top">',
      '    <button type="button" class="nc-brand" @click="go(\'#/\')" aria-label="На главную">',
      '      <b>Adminbot</b>',
      '    </button>',
      '    <div class="nc-crumbs"><strong>{{ pageTitle }}</strong></div>',
      '    <div class="nc-spacer"></div>',
      '    <neural-select class="nc-chat" :model-value="chatId" :options="chatOptions"',
      '                   label="Чат" aria-label="Активный чат" @change="selectChat" />',
      '    <div class="nc-top-actions">',
      '      <neural-select class="nc-quality" :model-value="quality" :options="qualityOptions"',
      '                     label="Эффекты" aria-label="Качество эффектов"',
      '                     @change="quality = $event" />',
      '      <button type="button" class="nc-btn nc-btn--quiet nc-vhs-btn"',
      '              :aria-pressed="vhs ? \'true\' : \'false\'"',
      '              @click="vhs = !vhs">VHS</button>',
      '      <button type="button" class="nc-btn nc-btn--quiet nc-exit-btn" @click="exit">Обычный вид</button>',
      '      <button type="button" class="nc-btn nc-btn--quiet nc-drawer-btn"',
      '              aria-label="Разделы" @click="drawer = !drawer">Разделы</button>',
      '    </div>',
      '  </header>',
      '  <aside class="nc-nav" aria-label="Разделы">',
      '    <div class="nc-nav__group">',
      '      <p class="nc-nav__label">Работа</p>',
      '      <button type="button" :aria-current="isHome ? \'page\' : null" @click="navigate(\'#/\')">',
      '<span>Статус</span></button>',
      '      <button type="button" @click="navigate(\'#/oversight\')">',
      '<span>Аналитика</span></button>',
      '    </div>',
      '    <div class="nc-nav__group">',
      '      <p class="nc-nav__label">Управление</p>',
      '      <button type="button" :aria-current="isSettings ? \'page\' : null" @click="navigate(\'#/ai/llm\')">',
      '<span>Настройки</span></button>',
      '      <button type="button" @click="navigate(\'#/modules\')">',
      '<span>Модули</span></button>',
      '      <button type="button" @click="navigate(\'#/memory\')">',
      '<span>Память</span></button>',
      '      <button type="button" @click="navigate(\'#/shop\')">',
      '<span>Магазин</span></button>',
      '    </div>',
      '    <div class="nc-nav__group">',
      '      <p class="nc-nav__label">Доступ</p>',
      '      <button type="button" @click="navigate(\'#/access\')">',
      '<span>Доступы</span></button>',
      '      <button type="button" @click="navigate(\'#/permsoc\')">',
      '<span>PERMsoc</span></button>',
      '      <button type="button" @click="navigate(\'#/how\')">',
      '<span>Справка</span></button>',
      '    </div>',
            '  </aside>',
      '  <div v-if="drawer" class="nc-drawer" role="dialog" aria-label="Разделы">',
      '    <div class="nc-nav__group">',
      '      <p class="nc-nav__label">Работа</p>',
      '      <button type="button" @click="navigate(\'#/\')"><span>Статус</span></button>',
      '      <button type="button" @click="navigate(\'#/oversight\')"><span>Аналитика</span></button>',
      '    </div>',
      '    <div class="nc-nav__group">',
      '      <p class="nc-nav__label">Управление</p>',
      '      <button type="button" @click="navigate(\'#/ai/llm\')"><span>Настройки</span></button>',
      '      <button type="button" @click="navigate(\'#/modules\')"><span>Модули</span></button>',
      '      <button type="button" @click="navigate(\'#/memory\')"><span>Память</span></button>',
      '      <button type="button" @click="navigate(\'#/shop\')"><span>Магазин</span></button>',
      '    </div>',
      '    <div class="nc-nav__group">',
      '      <p class="nc-nav__label">Доступ</p>',
      '      <button type="button" @click="navigate(\'#/access\')"><span>Доступы</span></button>',
      '      <button type="button" @click="navigate(\'#/permsoc\')"><span>PERMsoc</span></button>',
      '      <button type="button" @click="navigate(\'#/how\')"><span>Справка</span></button>',
      '    </div>',
      '    <div class="nc-drawer__actions">',
      '      <neural-select :model-value="quality" :options="qualityOptions" label="Эффекты"',
      '                     @change="quality = $event" />',
      '      <button type="button" class="nc-btn" :aria-pressed="vhs ? \'true\' : \'false\'"',
      '              @click="vhs = !vhs">VHS</button>',
      '      <button type="button" class="nc-btn" @click="exit">Обычный вид</button>',
      '    </div>',
      '  </div>',
      '  <main class="nc-main" ref="main" aria-label="Рабочая область">',
      '    <div v-if="sceneError" class="nc-error">{{ sceneError }}</div>',
      '    <template v-if="isHome">',
      '      <section class="nc-grid nc-grid--hero" data-particle-scroll>',
      '        <neural-frame variant="wide" :state="problem ? \'problem\' : \'normal\'" title="Состояние">',
      '          <template #actions>',
      '            <button type="button" class="nc-btn nc-btn--quiet" @click="refreshStatus">Обновить</button>',
      '          </template>',
      '          <div class="nc-hero__left">',
      '            <div class="nc-status-line" :data-state="problem ? \'problem\' : \'ok\'">',
      '              <span class="nc-pip" aria-hidden="true"></span>',
      '              <span>{{ statusLine }}</span>',
      '              <small>{{ stateLabel }}</small>',
      '            </div>',
      '            <div v-if="problem" class="nc-problem">{{ problem }}</div>',
      '            <div class="nc-kpis">',
      '              <div class="nc-kpi">',
      '                <div class="nc-kpi__label">Версия</div>',
      '                <div class="nc-kpi__value">{{ version }}</div>',
      '                <div class="nc-kpi__meta">запуск {{ fmt(bot.started_at) }}</div>',
      '              </div>',
      '              <div class="nc-kpi">',
      '                <div class="nc-kpi__label">Аптайм</div>',
      '                <div class="nc-kpi__value">{{ uptime }}</div>',
      '                <div class="nc-kpi__meta">{{ errorsLabel }}</div>',
      '              </div>',
      '              <div class="nc-kpi" :data-state="errorCount ? \'problem\' : null">',
      '                <div class="nc-kpi__label">Ошибки</div>',
      '                <div class="nc-kpi__value">{{ errorCount == null ? \'—\' : errorCount }}</div>',
      '                <div class="nc-kpi__meta">в журнале</div>',
      '              </div>',
      '              <div class="nc-kpi" :data-state="warnCount ? \'warning\' : null">',
      '                <div class="nc-kpi__label">Предупреждения</div>',
      '                <div class="nc-kpi__value">{{ warnCount == null ? \'—\' : warnCount }}</div>',
      '                <div class="nc-kpi__meta">в журнале</div>',
      '              </div>',
      '            </div>',
      '            <div class="nc-row"><span class="nc-row__label">Последнее действие</span>',
      '              <span class="nc-row__value">{{ lastActionText }}</span></div>',
      '            <div class="nc-row"><span class="nc-row__label">Контекст</span>',
      '              <span class="nc-row__value">{{ contextText }}</span></div>',
      '            <div v-if="contextPercent != null" class="nc-segbar" role="progressbar"',
      '                 aria-label="Заполнение контекста" aria-valuemin="0"',
      '                 aria-valuemax="100" :aria-valuenow="contextPercent">',
      '              <i v-for="(on, i) in seg(contextPercent, 22)" :key="\'ctx\' + i"',
      '                 :class="{ \'is-on\': on }"></i>',
      '            </div>',
      '            <div>',
      '              <h3 class="nc-h3">Модели</h3>',
      '              <div v-if="!llm.length" class="nc-empty">Провайдеры не настроены.</div>',
      '              <div v-for="m in llm" :key="m.module_id || m.provider" class="nc-llm-row">',
      '                <span class="nc-llm-row__role">{{ m.module_title || m.module_id }}</span>',
      '                <span class="nc-llm-row__model">{{ m.provider }} {{ m.model }}</span>',
      '                <span class="nc-llm-row__state" :data-ok="healthOk(m.health) ? \'1\' : \'0\'">',
      '                  {{ healthText(m.health) }}</span>',
      '              </div>',
      '            </div>',
      '          </div>',
      '        </neural-frame>',
      '        <neural-frame variant="vertical" title="Мозг">',
      '          <div class="nc-brain">',
      '            <canvas data-neural-brain aria-hidden="true"></canvas>',
      '          </div>',
      '        </neural-frame>',
      '      </section>',
      '      <div class="nc-grid nc-grid--three" data-particle-scroll>',
      '        <neural-frame variant="diagnostic" title="Ресурсы">',
      '          <div class="nc-row"><span class="nc-row__label">Процессор</span>',
      '            <span class="nc-row__value">{{ cpu == null ? \'—\' : cpu + \' %\' }}</span></div>',
      '          <div class="nc-segbar" :data-variant="Number(cpu) > 85 ? \'danger\' : \'normal\'"',
      '               role="progressbar" aria-label="Процессор" aria-valuemin="0"',
      '               aria-valuemax="100" :aria-valuenow="cpu || 0">',
      '            <i v-for="(on, i) in seg(cpu, 18)" :key="\'c\' + i" :class="{ \'is-on\': on }"></i>',
      '          </div>',
      '          <div class="nc-row"><span class="nc-row__label">Память</span>',
      '            <span class="nc-row__value">{{ memUsed }}</span></div>',
      '          <div class="nc-segbar" :data-variant="Number(ram) > 85 ? \'danger\' : \'normal\'"',
      '               role="progressbar" aria-label="Память" aria-valuemin="0"',
      '               aria-valuemax="100" :aria-valuenow="ram || 0">',
      '            <i v-for="(on, i) in seg(ram, 18)" :key="\'r\' + i" :class="{ \'is-on\': on }"></i>',
      '          </div>',
      '          <div class="nc-row"><span class="nc-row__label">Диск</span>',
      '            <span class="nc-row__value">{{ diskUsed }}</span></div>',
      '          <div class="nc-segbar" :data-variant="Number(disk) > 85 ? \'danger\' : \'normal\'"',
      '               role="progressbar" aria-label="Диск" aria-valuemin="0"',
      '               aria-valuemax="100" :aria-valuenow="disk || 0">',
      '            <i v-for="(on, i) in seg(disk, 18)" :key="\'d\' + i" :class="{ \'is-on\': on }"></i>',
      '          </div>',
      '          <div class="nc-mono-small">Нагрузка {{ server.loadavg ? server.loadavg.join(\' / \') : \'—\' }}</div>',
      '        </neural-frame>',
      '        <neural-frame variant="vertical" title="Доступность">',
      '          <div class="nc-row"><span class="nc-row__label">За сутки</span>',
      '            <span class="nc-row__value">{{ availTitle() }}</span></div>',
      '          <div v-if="availability.length" class="nc-avail" role="img"',
      '               :aria-label="availTitle()">',
      '            <i v-for="(b, i) in availability" :key="\'a\' + i"',
      '               :class="b.up ? \'is-up\' : \'is-down\'"></i>',
      '          </div>',
      '          <div v-else class="nc-empty">Данных о доступности нет.</div>',
      '          <div v-if="keySpark" class="nc-mono-small">{{ keySparkLabel }}</div>',
      '          <pre v-if="keySpark" class="nc-ascii" aria-hidden="true">{{ keySpark.text }}</pre>',
      '        </neural-frame>',
      '        <neural-frame variant="composite" title="События">',
      '          <template #actions>',
      '            <button type="button" class="nc-btn nc-btn--quiet" @click="refreshStatus">Обновить</button>',
      '          </template>',
      '          <div v-if="logsLoading" class="nc-skeleton" aria-hidden="true">',
      '            <span style="width: 72%"></span><span></span><span style="width: 54%"></span>',
      '          </div>',
      '          <div v-else-if="!logs.length" class="nc-empty">',
      '            <strong>Событий нет.</strong> Ошибки и предупреждения появятся здесь.',
      '          </div>',
      '          <div v-for="(l, i) in logs" :key="\'log\' + i" class="nc-log">',
      '            <div class="nc-log__meta">{{ fmt(l.ts) }}<br>{{ l.level }}</div>',
      '            <div class="nc-log__msg" :data-level="l.level">{{ l.message }}</div>',
      '          </div>',
      '          <div class="nc-quick">',
      '            <button type="button" class="nc-btn" @click="openOversight">Аналитика</button>',
      '            <button type="button" class="nc-btn" @click="openShop">Магазин</button>',
      '            <button type="button" class="nc-btn" @click="openAccess">Доступы</button>',
      '          </div>',
      '        </neural-frame>',
      '      </div>',
      '      <section class="nc-grid nc-grid--two" data-particle-scroll>',
      '        <neural-frame variant="diagnostic" title="Инициатива">',
      '          <div class="nc-row"><span class="nc-row__label">Решения за сутки</span>',
      '            <span class="nc-row__value">{{ intentFunnel ? intentFunnel.decisions_24h : \'—\' }}</span></div>',
      '          <div class="nc-row"><span class="nc-row__label">Отправлено</span>',
      '            <span class="nc-row__value">{{ intentFunnel ? intentFunnel.sent_24h : \'—\' }}</span></div>',
      '          <div class="nc-row"><span class="nc-row__label">Создано намерений</span>',
      '            <span class="nc-row__value">{{ intentFunnel ? intentFunnel.intents_created_24h : \'—\' }}</span></div>',
      '          <div class="nc-row"><span class="nc-row__label">Продюсеры</span>',
      '            <span class="nc-row__value">{{ intentFunnel ? intentFunnel.producers_24h : \'—\' }}</span></div>',
      '          <div class="nc-row"><span class="nc-row__label">Последний тик</span>',
      '            <span class="nc-row__value">{{ heartbeatText }}</span></div>',
      '        </neural-frame>',
      '        <neural-frame variant="composite" title="Переходы">',
      '          <div class="nc-quick">',
      '            <button type="button" class="nc-btn" @click="openOversight">Аналитика</button>',
      '            <button type="button" class="nc-btn" @click="openShop">Магазин</button>',
      '            <button type="button" class="nc-btn" @click="openMemory">Память</button>',
      '            <button type="button" class="nc-btn" @click="openModules">Модули</button>',
      '            <button type="button" class="nc-btn" @click="openAccess">Доступы</button>',
      '            <button type="button" class="nc-btn" @click="openPermsoc">PERMsoc</button>',
      '            <button type="button" class="nc-btn" @click="openHow">Справка</button>',
      '          </div>',
      '        </neural-frame>',
      '      </section>',
      '    </template>',
      '    <template v-else-if="isSettings">',
      '      <div class="nc-settings">',
      '        <neural-frame variant="vertical" title="Область">',
      '          <div class="nc-scope">',
      '            <span class="nc-scope__badge"><b>{{ scopeGlobal ? \'Глобально\' : \'Чат\' }}</b>{{ scopeLabel }}</span>',
      '            <neural-select :model-value="chatId" :options="chatOptions" label="Чат"',
      '                           aria-label="Область настроек" @change="selectChat" />',
      '            <p class="nc-mono-small">{{ scopeGlobal ? \'Изменения применятся ко всем чатам, где нет своего значения.\' : \'Изменения применятся только к выбранному чату.\' }}</p>',
      '          </div>',
      '          <div v-if="configLoading" class="nc-skeleton" aria-hidden="true">',
      '            <span style="width: 60%"></span><span></span><span style="width: 78%"></span>',
      '          </div>',
      '          <div v-else class="nc-cat-list" role="tablist" aria-label="Группы настроек">',
      '            <button v-for="c in categories" :key="c.id" type="button" role="tab"',
      '                    :aria-selected="category === c.id ? \'true\' : \'false\'"',
      '                    :aria-current="category === c.id ? \'true\' : null"',
      '                    @click="category = c.id">',
      '              <span>{{ c.label }}</span><em>{{ c.count }}</em>',
      '            </button>',
      '          </div>',
      '          <button type="button" class="nc-btn nc-btn--quiet" @click="reloadConfig">Перечитать</button>',
      '        </neural-frame>',
      '        <neural-frame variant="wide" :title="categoryTitle">',
      '          <div v-if="configError" class="nc-error">{{ configError }}</div>',
      '          <div v-if="configLoading" class="nc-skeleton" aria-hidden="true">',
      '            <span style="width: 88%"></span><span style="width: 64%"></span>',
      '            <span></span><span style="width: 72%"></span>',
      '          </div>',
      '          <div v-else-if="!categoryItems.length" class="nc-empty">',
      '            <strong>В этой группе нет доступных параметров.</strong>',
      '            Выберите другую группу или область.',
      '          </div>',
      '          <template v-else>',
      '            <div v-for="item in categoryItems" :key="item.key" class="nc-field"',
      '                 :data-readonly="item.can_edit === false ? \'1\' : \'0\'">',
      '              <div class="nc-field__text">',
      '                <label class="nc-field__title" :for="\'f-\' + item.key">{{ item.title || item.key }}</label>',
      '                <p v-if="item.description" class="nc-field__desc">{{ item.description }}</p>',
      '                <span v-if="item.can_edit === false" class="nc-readonly">только чтение</span>',
      '              </div>',
      '              <div class="nc-field__control">',
      '                <template v-if="controlType(item) === \'bool\'">',
      '                  <label class="nc-switch">',
      '                    <input type="checkbox" :id="\'f-\' + item.key"',
      '                           :checked="!!fieldValue(item)" :disabled="item.can_edit === false"',
      '                           @change="boolValue(item, $event)" />',
      '                    <span class="nc-switch__text">{{ fieldValue(item) ? \'включено\' : \'выключено\' }}</span>',
      '                  </label>',
      '                </template>',
      '                <template v-else-if="controlType(item) === \'textarea\'">',
      '                  <textarea class="nc-input" :id="\'f-\' + item.key" rows="6"',
      '                            :value="fieldValue(item)" :disabled="item.can_edit === false"',
      '                            @input="inputValue(item, $event)"></textarea>',
      '                </template>',
      '                <template v-else-if="controlType(item) === \'number\'">',
      '                  <input class="nc-input" type="number" :id="\'f-\' + item.key"',
      '                         :value="fieldValue(item)" :disabled="item.can_edit === false"',
      '                         @input="inputValue(item, $event)" />',
      '                </template>',
      '                <template v-else-if="controlType(item) === \'time\'">',
      '                  <input class="nc-input" type="time" :id="\'f-\' + item.key"',
      '                         :value="fieldValue(item)" :disabled="item.can_edit === false"',
      '                         @input="inputValue(item, $event)" />',
      '                </template>',
      '                <template v-else>',
      '                  <input class="nc-input" type="text" :id="\'f-\' + item.key"',
      '                         :value="fieldValue(item)" :disabled="item.can_edit === false"',
      '                         @input="inputValue(item, $event)" />',
      '                </template>',
      '              </div>',
      '            </div>',
      '          </template>',
      '          <div class="nc-savebar">',
      '            <span class="nc-savebar__state" :data-state="saveState.state">{{ saveText }}</span>',
      '            <div class="nc-savebar__actions">',
      '              <button type="button" class="nc-btn nc-btn--quiet"',
      '                      :disabled="!dirtyCount || saving" @click="resetDrafts">Отменить</button>',
      '              <button type="button" class="nc-btn nc-btn--accent"',
      '                      :disabled="!dirtyCount || saving" @click="save">',
      '                {{ saving ? \'Сохраняем\' : \'Сохранить\' }}',
      '              </button>',
      '            </div>',
      '          </div>',
      '        </neural-frame>',
      '      </div>',
      '    </template>',
      '  </main>',
      '  <footer class="nc-statusbar">',
      '    <span :data-problem="problem ? \'1\' : \'0\'"><span class="nc-dot"></span>{{ statusLine }}</span>',
      '    <span class="nc-statusbar__hide-sm">Версия <b>{{ version }}</b></span>',
      '    <span class="nc-statusbar__hide-sm">Проверено <b>{{ lastChecked }}</b></span>',
      '    <span class="nc-statusbar__gap"></span>',
                        '  </footer>',
      '  <Teleport to="body">',
      '    <div v-if="modal" class="nc-modal-backdrop" @mousedown.self="modalStay">',
      '      <div class="nc-modal" ref="modalBox" role="dialog" aria-modal="true" aria-labelledby="nc-modal-title">',
      '        <h2 id="nc-modal-title">Несохранённые изменения</h2>',
      '        <p>В настройках есть несохранённые значения. Сохранить их перед переходом?</p>',
      '        <div class="nc-modal__actions">',
      '          <button type="button" class="nc-btn nc-btn--quiet" @click="modalStay">Остаться</button>',
      '          <button type="button" class="nc-btn" @click="modalDiscard">Перейти без сохранения</button>',
      '          <button type="button" class="nc-btn nc-btn--accent" @click="modalSave">Сохранить и перейти</button>',
      '        </div>',
      '      </div>',
      '    </div>',
      '  </Teleport>',
      '</div>'
    ].join('\n')
  };

  // `configVersion` is read through a computed method because Vue cannot watch
  // a `$root` member directly in Options API without a getter.
  NeuralConsole.computed.configItemsVersion = function () {
    return this.computeConfigVersion();
  };

  root.__NeuralConsole = {
    console: NeuralConsole,
    frame: NeuralFrame,
    select: NeuralSelect
  };
})(typeof window === 'undefined' ? globalThis : window);
