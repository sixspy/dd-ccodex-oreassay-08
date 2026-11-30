window.OALabs = {
  props: ["refreshKey"],
  data() { return { rows: [], mutex: [], err: "", loading: false, filter: "" }; },
  computed: {
    filtered() {
      const q = this.filter.trim().toLowerCase();
      if (!q) return this.rows;
      return this.rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    },
    heldMutex() { return this.mutex.filter((m) => m.state === "held"); },
  },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      this.loading = true;
      try {
        this.rows = await OAApi.labs();
        this.mutex = await OAApi.labMutex();
        this.err = "";
      } catch (e) { this.err = e.message; }
      finally { this.loading = false; }
    },
    rowClass(row) {
      const s = row.status;
      if (s === "sealed" || s === "locked" || s === "posted" || s === "released" || s === "held") return "row-ok";
      if (s === "draft" || s === "open" || s === "running" || s === "idle") return "row-warn";
      if (s === "rejected" || s === "voided" || s === "lost") return "row-bad";
      return "";
    },
    runClass(r) {
      if (r.run_status === "running") return "row-ok";
      if (r.run_status === "draft") return "row-warn";
      return "";
    },
  },
  template: `
  <div class="view-labs">
    <div class="view-head">
      <h2 class="section-title">化验台台账</h2>
      <input class="filter-input" v-model="filter" placeholder="筛选关键字…" />
    </div>
    <p class="hint rule">复检=新 ASY：跑次号一次定，化验页不设改号口；台位在检复检跑次按链条图展示。</p>
    <div class="msg err" v-if="err">{{ err }}</div>
    <p class="hint" v-if="loading">加载中…</p>
    <div class="table-wrap" v-else>
      <table class="data-table">
        <thead><tr><th>code</th><th>name</th><th>location</th><th>instrument</th><th>status</th><th>在检</th></tr></thead>
        <tbody>
          <tr v-for="row in filtered" :key="row.id" :class="rowClass(row)">
            <td>{{ row.code }}</td><td>{{ row.name }}</td><td>{{ row.location }}</td>
            <td>{{ row.instrument }}</td><td>{{ row.status }}</td><td>{{ row.running_assays }}</td>
          </tr>
        </tbody>
      </table>
      <p class="foot" v-if="!filtered.length">暂无记录。</p>
      <p class="foot">共 {{ filtered.length }} 条 · 接口 /api/labs</p>
    </div>
    <section class="panel" v-for="b in filtered" :key="'chain-' + b.id" v-show="b.reject_chain && b.reject_chain.length">
      <h3>跑次链条图 · {{ b.name }}</h3>
      <table class="data-table">
        <thead><tr><th>复检跑次</th><th>状态</th><th>退样单</th></tr></thead>
        <tbody>
          <tr v-for="r in b.reject_chain" :key="r.run_code" :class="runClass(r)">
            <td>{{ r.run_code }}</td><td>{{ r.run_status }}</td><td>{{ r.reject_code || "—" }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <section class="panel" v-if="heldMutex.length">
      <h3>复检跑次互斥 · 当前持有</h3>
      <table class="data-table">
        <thead><tr><th>mutex_key</th><th>intent</th><th>holder</th></tr></thead>
        <tbody>
          <tr v-for="m in heldMutex" :key="m.id">
            <td>{{ m.mutex_key }}</td><td>{{ m.intent_code }}</td><td>{{ m.holder }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <section class="panel help">
      <h3>业务提示</h3>
      <p>复检必起新跑次号，严禁复用旧 ASY；交班附跑次链条图。</p>
      <p>邻线台位互斥话术不入本册，本册只认「复检跑次互斥」占位键。</p>
    </section>
  </div>`
};
