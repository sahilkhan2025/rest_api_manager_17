/** @odoo-module **/

import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { DomainSelector } from "@web/core/domain_selector/domain_selector";

class ApiExplorerApp extends Component {
    setup() {
        this.state = useState({
            models: [],
            apiKey: localStorage.getItem("api_explorer_api_key") || "",
            showApiKey: false,
            model: null,
            method: null,
            fields: null,
            formData: {},
            recordId: null,
            domain: "[]",
            page: 1,
            pageSize: 100,
            totalCount: 0,
            totalPages: 0,
            hasNext: false,
            hasPrevious: false,
            loading: false,
        });

        this.notification = useService("notification");
        this.action = useService("action");

        onWillStart(async () => {
            this.state.models = await rpc("/api_explorer/models");
        });
    }

    // ── API Key ───────────────────────────────────────────────────────────────

    onApiKeyInput(ev) {
        const key = ev.target.value.trim();
        this.state.apiKey = key;
        if (key) {
            localStorage.setItem("api_explorer_api_key", key);
        } else {
            localStorage.removeItem("api_explorer_api_key");
        }
    }

    toggleApiKeyVisibility() {
        this.state.showApiKey = !this.state.showApiKey;
    }

    clearApiKey() {
        this.state.apiKey = "";
        localStorage.removeItem("api_explorer_api_key");
        this.notification.add("API Key cleared", { type: "info" });
    }

    // ── Model / Method ────────────────────────────────────────────────────────

    async onModelChange(ev) {
        this.state.model       = ev.target.value;
        // ✅ Keep method so UI stays visible
        this.state.fields      = null;
        this.state.formData    = {};
        this.state.recordId    = null;
        this.state.domain      = "[]";
        this.state.page        = 1;
        this.state.totalCount  = 0;
        this.state.totalPages  = 0;
        this.state.hasNext     = false;
        this.state.hasPrevious = false;

        // ✅ Re-fetch fields for new model if method already selected
        if (this.state.method && ["post", "put"].includes(this.state.method)) {
            this.state.fields = await rpc("/api_explorer/fields", {
                model: this.state.model,
            });
        }
    }

    async onMethodChange(ev) {
        this.state.method      = ev.target.value;
        this.state.formData    = {};
        this.state.recordId    = null;
        this.state.page        = 1;
        this.state.totalCount  = 0;
        this.state.domain      = "[]";
        this.state.hasNext     = false;
        this.state.hasPrevious = false;

        if (["post", "put"].includes(this.state.method)) {
            this.state.fields = await rpc("/api_explorer/fields", {
                model: this.state.model,
            });
        }
    }

    // ── Domain ────────────────────────────────────────────────────────────────

    onDomainUpdate(newDomain) {
        this.state.domain = newDomain;
    }

    castFormData() {
    const casted = {};
    for (const [key, value] of Object.entries(this.state.formData)) {
        const fieldMeta = this.state.fields?.[key];
        const type = fieldMeta?.type;

        if (value === "" || value === null || value === undefined) {
            continue; // skip empty fields
        }

        switch (type) {
            case "integer":
            case "many2one":
                casted[key] = parseInt(value, 10);
                break;
            case "float":
            case "monetary":
                casted[key] = parseFloat(value);
                break;
            case "boolean":
                casted[key] = value === "true" || value === "1" || value === true;
                break;
            case "many2many":
            case "one2many":
                // Expect comma-separated IDs like "1,2,3"
                casted[key] = [[6, 0, value.split(",").map(v => parseInt(v.trim(), 10))]];
                break;
            default:
                // char, text, date, datetime, selection → keep as string
                casted[key] = value;
        }
    }
    return casted;
}

    // ── GET + pagination ──────────────────────────────────────────────────────

    async fetchGetRecords() {
        try {
            this.state.loading = true;
            const response = await rpc("/api_explorer/get", {
                model:     this.state.model,
                page:      this.state.page,
                page_size: this.state.pageSize,
                domain:    this.state.domain,
            });
            this.state.totalCount  = response.total_count;
            this.state.totalPages  = response.total_pages;
            this.state.hasNext     = response.has_next;
            this.state.hasPrevious = response.has_previous;
            this.notification.add(
                `Successfully fetched ${response.count} records.`,
                { type: "success", sticky: false }
            );
        } catch (err) {
            this.notification.add(`Error: ${err.message || err}`, { type: "danger" });
        } finally {
            this.state.loading = false;
        }
    }

    async goToFirstPage()    { this.state.page = 1;                     await this.fetchGetRecords(); }
    async goToPreviousPage() { if (this.state.hasPrevious) { this.state.page--; await this.fetchGetRecords(); } }
    async goToNextPage()     { if (this.state.hasNext)     { this.state.page++; await this.fetchGetRecords(); } }
    async goToLastPage()     { this.state.page = this.state.totalPages; await this.fetchGetRecords(); }
    async goToPage(n)        { if (n >= 1 && n <= this.state.totalPages) { this.state.page = n; await this.fetchGetRecords(); } }

    onPageSizeChange(ev) {
        this.state.pageSize = Number(ev.target.value);
        this.state.page = 1;
    }

    // ── POST ──────────────────────────────────────────────────────────────────

    async createRecord() {
        try {
            const response = await rpc("/api_explorer/create", {
                model:  this.state.model,
                values: this.state.formData,
            });
            if (response.error) {
                this.notification.add(`Error: ${response.error}`, { type: "danger" });
            } else {
                this.notification.add(`Record created! ID: ${response.id}`, { type: "success" });
                this.state.formData = {};
            }
        } catch (err) {
            this.notification.add(`Error: ${err.message || err}`, { type: "danger" });
        }
    }

    // ── PUT ───────────────────────────────────────────────────────────────────

    async updateRecord() {
        if (!this.state.recordId) {
            this.notification.add("Record ID is required", { type: "warning" });
            return;
        }
        try {
            const response = await rpc("/api_explorer/update", {
                model:     this.state.model,
                record_id: Number(this.state.recordId),
                values:    this.state.formData,
            });
            if (response.error) {
                this.notification.add(`Error: ${response.error}`, { type: "danger" });
            } else {
                this.notification.add("Record updated!", { type: "success" });
            }
        } catch (err) {
            this.notification.add(`Error: ${err.message || err}`, { type: "danger" });
        }
    }

    // ── DELETE ────────────────────────────────────────────────────────────────

    async deleteRecord() {
        if (!this.state.recordId) {
            this.notification.add("Record ID is required", { type: "warning" });
            return;
        }
        try {
            const response = await rpc("/api_explorer/delete", {
                model:     this.state.model,
                record_id: Number(this.state.recordId),
            });
            if (response.error) {
                this.notification.add(`Error: ${response.error}`, { type: "danger" });
            } else {
                this.notification.add("Record deleted!", { type: "success" });
                this.state.recordId = null;
            }
        } catch (err) {
            this.notification.add(`Error: ${err.message || err}`, { type: "danger" });
        }
    }

    // ── cURL ──────────────────────────────────────────────────────────────────

    generateCurl() {
        const baseUrl = window.location.origin;
        const model   = this.state.model;
        const apiKey  = this.state.apiKey || "YOUR_API_KEY";

        if (this.state.method === "get") {
            const params = new URLSearchParams({
                page:      this.state.page,
                page_size: this.state.pageSize,
            });
            if (this.state.domain && this.state.domain !== "[]") {
                params.append("domain", this.state.domain);
            }
            return (
                `curl -X GET "${baseUrl}/api/v1/${model}?${params.toString()}" \\\n` +
                `  -H "X-API-KEY: ${apiKey}"`
            );
        }

        if (this.state.method === "post") {
            // ✅ Cast types before building cURL body
            const data = Object.keys(this.state.formData).length
                ? this.castFormData()
                : { example_field: "example_value" };
            return (
                `curl -X POST "${baseUrl}/api/v1/${model}" \\\n` +
                `  -H "X-API-KEY: ${apiKey}" \\\n` +
                `  -H "Content-Type: application/json" \\\n` +
                `  -d '${JSON.stringify(data, null, 2)}'`
            );
        }

        if (this.state.method === "put") {
            const recordId = this.state.recordId || "RECORD_ID";
            // ✅ Cast types before building cURL body
            const data = Object.keys(this.state.formData).length
                ? this.castFormData()
                : { example_field: "updated_value" };
            return (
                `curl -X PUT "${baseUrl}/api/v1/${model}/${recordId}" \\\n` +
                `  -H "X-API-KEY: ${apiKey}" \\\n` +
                `  -H "Content-Type: application/json" \\\n` +
                `  -d '${JSON.stringify(data, null, 2)}'`
            );
        }

        if (this.state.method === "delete") {
            const recordId = this.state.recordId || "RECORD_ID";
            return (
                `curl -X DELETE "${baseUrl}/api/v1/${model}/${recordId}" \\\n` +
                `  -H "X-API-KEY: ${apiKey}"`
            );
        }

        return "";
    }

    async createRecord() {
        try {
            const response = await rpc("/api_explorer/create", {
                model:  this.state.model,
                values: this.castFormData(), 
            });
            if (response.error) {
                this.notification.add(`Error: ${response.error}`, { type: "danger" });
            } else {
                this.notification.add(`Record created! ID: ${response.id}`, { type: "success" });
                this.state.formData = {};
            }
        } catch (err) {
            this.notification.add(`Error: ${err.message || err}`, { type: "danger" });
        }
    }

    async updateRecord() {
        if (!this.state.recordId) {
            this.notification.add("Record ID is required", { type: "warning" });
            return;
        }
        try {
            const response = await rpc("/api_explorer/update", {
                model:     this.state.model,
                record_id: Number(this.state.recordId),
                values:    this.castFormData(), // ✅ cast
            });
            if (response.error) {
                this.notification.add(`Error: ${response.error}`, { type: "danger" });
            } else {
                this.notification.add("Record updated!", { type: "success" });
            }
        } catch (err) {
            this.notification.add(`Error: ${err.message || err}`, { type: "danger" });
        }
    }

    async copyCurl() {
        const curl = this.generateCurl();
        if (!curl) return;
        try {
            await navigator.clipboard.writeText(curl);
            this.notification.add("cURL copied to clipboard", { type: "success" });
        } catch {
            this.notification.add("Failed to copy cURL", { type: "danger" });
        }
    }

    // ── Pagination page numbers ───────────────────────────────────────────────

    getPageNumbers() {
        const pages = [];
        const { page: cur, totalPages: tot } = this.state;
        if (tot <= 7) {
            for (let i = 1; i <= tot; i++) pages.push(i);
        } else {
            pages.push(1);
            if (cur > 3) pages.push("...");
            const start = Math.max(2, cur - 1);
            const end   = Math.min(tot - 1, cur + 1);
            for (let i = start; i <= end; i++) if (i !== 1 && i !== tot) pages.push(i);
            if (cur < tot - 2) pages.push("...");
            pages.push(tot);
        }
        return pages;
    }
}

ApiExplorerApp.components = { DomainSelector };
ApiExplorerApp.template = "api_explorer.ApiExplorerApp";
registry.category("actions").add("api_explorer", ApiExplorerApp);