/* 药企数据迁移实施工作台前端：单页、无构建步骤、直接使用 Vue 3 全局构建。 */
const { createApp } = Vue;

createApp({
  data() {
    return {
      activeTab: "overview",
      overview: null,
      rules: { training: null, visits: null },
      runs: [],
      error: "",
      pageSize: 15,
      trainingExceptionFilter: { rule_id: "", q: "" },
      trainingExceptions: { items: [], total: 0, page: 1 },
      trainingRecordFilter: { status: "", department: "", q: "" },
      trainingRecords: { items: [], total: 0, page: 1 },
      visitFilter: { region: "", tier: "", month: "", q: "" },
      visits: { items: [], total: 0, page: 1 },
    };
  },
  computed: {
    completionRate() {
      if (!this.overview || !this.overview.training.run) return "0.0%";
      const accepted = this.overview.training.run.accepted_rows;
      const completed = this.overview.training.status.completed;
      return accepted ? `${((completed / accepted) * 100).toFixed(1)}%` : "0.0%";
    },
  },
  mounted() {
    this.loadOverview();
    this.loadRules();
  },
  methods: {
    async get(path, params = {}) {
      const query = new URLSearchParams();
      Object.entries(params).forEach(([key, value]) => {
        if (value !== "" && value !== null && value !== undefined) query.set(key, value);
      });
      const suffix = query.toString() ? `?${query}` : "";
      const response = await fetch(path + suffix);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "请求失败");
      return data;
    },
    async guard(task) {
      this.error = "";
      try {
        await task();
      } catch (error) {
        this.error = error.message || String(error);
      }
    },
    loadOverview() {
      return this.guard(async () => {
        this.overview = await this.get("/api/overview");
      });
    },
    loadRules() {
      return this.guard(async () => {
        this.rules = await this.get("/api/rules");
      });
    },
    switchTab(tab) {
      this.activeTab = tab;
      if (tab === "overview") this.loadOverview();
      if (tab === "training-exceptions") this.loadTrainingExceptions(1);
      if (tab === "training-records") this.loadTrainingRecords(1);
      if (tab === "visits") this.loadVisits(1);
      if (tab === "runs") this.loadRuns();
    },
    loadTrainingExceptions(page = 1) {
      return this.guard(async () => {
        const data = await this.get("/api/training/exceptions", {
          ...this.trainingExceptionFilter,
          page,
          page_size: this.pageSize,
        });
        this.trainingExceptions = { ...data, page: data.page || page };
      });
    },
    loadTrainingRecords(page = 1) {
      return this.guard(async () => {
        const data = await this.get("/api/training/records", {
          ...this.trainingRecordFilter,
          page,
          page_size: this.pageSize,
        });
        this.trainingRecords = { ...data, page: data.page || page };
      });
    },
    loadVisits(page = 1) {
      return this.guard(async () => {
        const data = await this.get("/api/visits", {
          ...this.visitFilter,
          page,
          page_size: this.pageSize,
        });
        this.visits = { ...data, page: data.page || page };
      });
    },
    loadRuns() {
      return this.guard(async () => {
        const data = await this.get("/api/runs");
        this.runs = data.items;
      });
    },
    statusClass(status) {
      if (status === "已完成") return "good";
      if (status === "逾期") return "warn";
      return "normal";
    },
  },
}).mount("#app");
