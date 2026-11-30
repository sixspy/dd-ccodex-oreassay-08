window.OASamples = {
  props: ["refreshKey"],
  data() { return { rows: [], chain: null, err: "", loading: false, filter: "" }; },
  computed: {
    filtered() {
      const q = this.filter.trim().toLowerCase();
      if (!q) return this.rows;
      return this.rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    }
  },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      this.loading = true;
      try { this.rows = await OAApi.samples(); this.err = ""; }
      catch (e) { this.err = e.message; }
      finally { this.loading = false; }
    },
    async showChain(row) {
      try { this.chain = await OAApi.rejectChain(row.id); }
      catch (e) { this.err = e.message; }
    },
    rowClass(row) {
      const s = row.status;
      if (s === "sealed" || s === "locked" || s === "posted" || s === "released") return "row-ok";
      if (s === "draft" || s === "open" || s === "running") return "row-warn";
      if (s === "rejected" || s === "voided") return "row-bad";
      return "";
    }
  },
  template: `
  <div class="view-samples">
    <div class="view-head">
      <h2 class="section-title">封样台账</h2>
      <input class="filter-input" v-model="filter" placeholder="筛选关键字…" />
    </div>
    <div class="msg err" v-if="err">{{ err }}</div>
    <p class="hint" v-if="loading">加载中…</p>
    <div class="table-wrap" v-else>
      <table class="data-table">
        <thead><tr><th>code</th><th>lot_code</th><th>status</th><th>weight_kg</th><th>sealed_at</th><th>复检链</th></tr></thead>
        <tbody>
          <tr v-for="row in filtered" :key="row.id" :class="rowClass(row)">
            <td>{{ row.code }}</td><td>{{ row.lot_code }}</td><td>{{ row.status }}</td><td>{{ row.weight_kg }}</td>
            <td>{{ row.sealed_at }}</td>
            <td><button type="button" class="btn ghost tiny" @click="showChain(row)">查</button></td>
          </tr>
        </tbody>
      </table>
      <p class="foot" v-if="!filtered.length">暂无记录。</p>
      <p class="foot">共 {{ filtered.length }} 条 · 接口 /api/samples</p>
    </div>
    <section class="panel" v-if="chain && chain.links.length">
      <h3>封样 ↔ 复检跑次链 · {{ chain.sample_id }}</h3>
      <p class="foot">互斥键 {{ chain.mutex_key }} · 持有 {{ chain.mutex_holder || "无" }}</p>
      <table class="data-table">
        <thead><tr><th>退样单</th><th>复检跑次</th><th>跑次状态</th><th>作废证</th></tr></thead>
        <tbody>
          <tr v-for="l in chain.links" :key="l.reject_id">
            <td>{{ l.reject_code }}</td><td>{{ l.run_code_actual || "未新跑次" }}</td>
            <td>{{ l.run_status || "—" }}</td><td>{{ l.voided_cert_code || "—" }}</td>
          </tr>
        </tbody>
      </table>
    </section>
    <section class="panel help">
      <h3>业务提示</h3>
      <p>退样复检须新建化验跑次，新跑次须链封样与退样单；封样为复检跑次链首环。</p>
      <p>复检跑次链由化验台页链条图呈现，封样页只认矿样状态。</p>
    </section>
  </div>`
};
