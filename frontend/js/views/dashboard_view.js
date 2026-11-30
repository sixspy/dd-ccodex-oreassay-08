window.OADashboard = {
  props: ["refreshKey"],
  data() { return { d: null, err: "" }; },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      try { this.d = await OAApi.dashboard(); this.err = ""; }
      catch (e) { this.err = e.message; }
    }
  },
  template: `
  <div class="view-dashboard">
    <h2 class="section-title">化验交割总览</h2>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="grid-cards" v-if="d">
      <div class="stat" v-for="(v,k) in statMap" :key="k"><div class="k">{{ k }}</div><div class="v">{{ v }}</div></div>
    </div>
    <div class="panel" v-if="d">
      <h3>业务骨架</h3>
      <p>{{ d.skeleton }}</p>
      <h3>H3 备择写路径</h3>
      <ul><li v-for="(h,i) in d.h3_candidates" :key="i">{{ h }}</li></ul>
      <h3>复检跑次口径</h3>
      <div class="grid-cards">
        <div class="stat"><div class="k">正式复检跑次</div><div class="v">{{ d.reject_runs_formal }}</div></div>
        <div class="stat"><div class="k">影子草案</div><div class="v">{{ d.reject_runs_shadow }}</div></div>
        <div class="stat"><div class="k">未新跑次退样</div><div class="v">{{ d.rejects_without_run }}</div></div>
        <div class="stat"><div class="k">复检齐套</div><div class="v">{{ d.reject_complete ? "齐" : "未齐" }}</div></div>
      </div>
      <div class="msg err" v-if="d.rejects_without_run > 0">有 {{ d.rejects_without_run }} 笔退样未挂新跑次，不得判齐套复检。</div>
      <h3>矿批状态分布</h3>
      <div class="grid-cards">
        <div class="stat" v-for="(v,k) in d.lots_by_status" :key="k">
          <div class="k">{{ k }}</div><div class="v">{{ v }}</div>
        </div>
      </div>
    </div>
  </div>`,
  computed: {
    statMap() {
      if (!this.d) return {};
      const d = this.d;
      return {
        "矿山": d.mines,
        "矿批": d.ore_lots,
        "已封样": d.samples_sealed,
        "待封样": d.samples_draft,
        "正式证": d.official_grade_certs,
        "扣湿锁定": d.moisture_locked,
        "交割回写": d.settle_posted,
        "发运放行": d.ship_released,
        "在检批次": d.assay_running,
        "开放退样": d.open_rejects,
        "正式复检跑次": d.reject_runs_formal,
        "化验台": d.lab_benches,
      };
    },
  },
};
