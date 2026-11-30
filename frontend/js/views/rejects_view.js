window.OARejects = {
  props: ["refreshKey"],
  data() {
    return {
      rows: [], err: "", ok: "", loading: false, filter: "",
      form: { code: "", sample_id: "", reason: "", run_code: "", bench_id: 1 },
      chain: null, mutexRows: [],
    };
  },
  computed: {
    filtered() {
      const q = this.filter.trim().toLowerCase();
      if (!q) return this.rows;
      return this.rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    },
    ruleText() {
      return "复检必须新建化验跑次：一次定跑次号，严禁复用旧 ASY，正式簿与影子草案分账。";
    },
  },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      this.loading = true;
      try {
        this.rows = await OAApi.rejects();
        this.mutexRows = await OAApi.labMutex();
        this.err = "";
      } catch (e) { this.err = e.message; }
      finally { this.loading = false; }
    },
    async openDirect() {
      this.err = ""; this.ok = "";
      try {
        const body = {
          code: this.form.code, sample_id: Number(this.form.sample_id),
          reason: this.form.reason, run_code: this.form.run_code.trim(),
          bench_id: Number(this.form.bench_id),
        };
        await OAApi.openReject(body);
        this.ok = "甲路径：退样与新跑次同事务落账。";
        await this.load();
      } catch (e) { this.err = e.message; }
    },
    async openShadow() {
      this.err = ""; this.ok = "";
      try {
        const body = {
          code: this.form.code, sample_id: Number(this.form.sample_id),
          reason: this.form.reason, run_code: this.form.run_code.trim(),
          bench_id: Number(this.form.bench_id),
        };
        const res = await OAApi.draftReject(body);
        this.ok = res.mutex_state === "lost"
          ? "乙路径：争用败方只落影子草案，不得升正式。"
          : "乙路径：影子跑次草案已落，正式跑次区零改，待立项后原子升正。";
        await this.load();
      } catch (e) { this.err = e.message; }
    },
    async showChain(row) {
      try { this.chain = await OAApi.rejectChain(row.sample_id); }
      catch (e) { this.err = e.message; }
    },
    rowClass(row) {
      const s = row.status;
      if (s === "reassaying" || s === "held") return "row-ok";
      if (s === "open" || s === "draft") return "row-warn";
      if (s === "rejected" || s === "voided" || s === "lost") return "row-bad";
      return "";
    },
  },
  template: `
  <div class="view-rejects">
    <div class="view-head">
      <h2 class="section-title">退样复检台账</h2>
      <input class="filter-input" v-model="filter" placeholder="筛选关键字…" />
    </div>
    <p class="hint rule">{{ ruleText }}</p>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="msg ok" v-if="ok">{{ ok }}</div>
    <section class="panel">
      <h3>复检立项（必填新跑次号）</h3>
      <div class="actions">
        <input v-model="form.code" placeholder="退样单号 RJ-…" />
        <input v-model="form.sample_id" placeholder="矿样 id" />
        <input v-model="form.run_code" placeholder="新跑次号 ASY-RJ-…" />
        <input v-model="form.bench_id" placeholder="化验台 id" />
        <input v-model="form.reason" placeholder="退样原因" />
      </div>
      <div class="actions">
        <button type="button" class="btn primary" @click="openDirect">甲：退样并新建跑次</button>
        <button type="button" class="btn ghost" @click="openShadow">乙：只落影子草案</button>
      </div>
      <p class="foot">甲路径无新跑次号则整笔拒写、正式簿零增；乙路径正式跑次区零改，升正须立项后由主任执行。</p>
    </section>
    <p class="hint" v-if="loading">加载中…</p>
    <div class="table-wrap" v-else>
      <table class="data-table">
        <thead><tr><th>code</th><th>sample_code</th><th>reason</th><th>status</th><th>run_code</th><th>assay_run_code</th><th>run_status</th><th>链</th></tr></thead>
        <tbody>
          <tr v-for="row in filtered" :key="row.id" :class="rowClass(row)">
            <td>{{ row.code }}</td><td>{{ row.sample_code }}</td><td>{{ row.reason }}</td>
            <td>{{ row.status }}</td><td>{{ row.run_code || "—" }}</td>
            <td>{{ row.assay_run_code || "未新跑次" }}</td><td>{{ row.run_status || "—" }}</td>
            <td><button type="button" class="btn ghost tiny" @click="showChain(row)">链条</button></td>
          </tr>
        </tbody>
      </table>
      <p class="foot" v-if="!filtered.length">暂无记录。</p>
      <p class="foot">共 {{ filtered.length }} 条 · 接口 /api/rejects</p>
    </div>
    <section class="panel" v-if="chain">
      <h3>复检跑次复现链 · {{ chain.sample_id }}</h3>
      <p class="foot">互斥键 {{ chain.mutex_key }} · 持有 {{ chain.mutex_holder || "无" }}</p>
      <table class="data-table">
        <thead><tr><th>退样单</th><th>跑次</th><th>跑次状态</th><th>封样</th><th>作废证</th></tr></thead>
        <tbody>
          <tr v-for="l in chain.links" :key="l.reject_id">
            <td>{{ l.reject_code }}</td><td>{{ l.run_code_actual || "未新跑次" }}</td>
            <td>{{ l.run_status || "—" }}</td><td>{{ l.sample_code }}（{{ l.sample_status }}）</td>
            <td>{{ l.voided_cert_code || "—" }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <section class="panel" v-if="mutexRows.length">
      <h3>复检跑次互斥占位</h3>
      <table class="data-table">
        <thead><tr><th>mutex_key</th><th>intent</th><th>holder</th><th>state</th></tr></thead>
        <tbody>
          <tr v-for="m in mutexRows" :key="m.id" :class="rowClass(m)">
            <td>{{ m.mutex_key }}</td><td>{{ m.intent_code }}</td><td>{{ m.holder }}</td><td>{{ m.state }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <section class="panel help">
      <h3>业务提示</h3>
      <p>复检必起新跑次号；新跑次须链封样与退样单，旧 ASY 只读不复用。</p>
      <p>甲路径整笔拒写、正式簿零增；乙路径只落影子草案，夺键败方不升正式。</p>
    </section>
  </div>`
};
