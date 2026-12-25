const adminForm = document.getElementById("adminForm");
const adminDaysSelect = document.getElementById("adminDaysSelect");
const loadDashboardButton = document.getElementById("loadDashboardButton");
const adminNotice = document.getElementById("adminNotice");
const dailyBody = document.getElementById("dailyBody");
const topQuestionsBody = document.getElementById("topQuestionsBody");
const recentErrorsBody = document.getElementById("recentErrorsBody");
const eventsBody = document.getElementById("eventsBody");
const eventsSummary = document.getElementById("eventsSummary");
const prevPageButton = document.getElementById("prevPageButton");
const nextPageButton = document.getElementById("nextPageButton");

const EVENTS_PAGE_SIZE = 50;

let adminState = {
    days: 7,
    offset: 0,
    total: 0
};


function setNotice(message, isError = false) {
    adminNotice.textContent = message;
    adminNotice.classList.toggle("error", isError);
}


async function requestAdminData(path) {
    const response = await fetch(path);

    const result = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(result.detail || "请求管理数据失败");
    }

    return result;
}


function addRow(tbody, cells, className = "") {
    const row = document.createElement("tr");

    if (className) {
        row.className = className;
    }

    cells.forEach(cell => {
        const tableCell = document.createElement("td");
        tableCell.textContent = cell;
        row.appendChild(tableCell);
    });

    tbody.appendChild(row);
}


function addEmptyRow(tbody, message = "暂无数据") {
    const row = document.createElement("tr");
    const cell = document.createElement("td");

    cell.colSpan = 100;
    cell.className = "empty-row";
    cell.textContent = message;
    row.appendChild(cell);
    tbody.appendChild(row);
}


function formatDuration(value) {
    if (value === null || value === undefined) {
        return "--";
    }

    return `${Math.round(value)} ms`;
}


function renderStats(stats) {
    document.getElementById("metricTotal").textContent =
        String(stats.total_count);
    document.getElementById("metricSuccessRate").textContent =
        `${stats.success_rate}%`;
    document.getElementById("metricSessions").textContent =
        String(stats.active_sessions);
    document.getElementById("metricAvgDuration").textContent =
        formatDuration(stats.avg_duration_ms);
    document.getElementById("metricP95Duration").textContent =
        formatDuration(stats.p95_duration_ms);

    dailyBody.innerHTML = "";
    topQuestionsBody.innerHTML = "";
    recentErrorsBody.innerHTML = "";

    if (!stats.daily.length) {
        addEmptyRow(dailyBody);
    } else {
        stats.daily.forEach(item => {
            addRow(
                dailyBody,
                [
                    item.day,
                    item.total_count,
                    item.success_count,
                    item.total_count - item.success_count,
                    formatDuration(item.avg_duration_ms)
                ]
            );
        });
    }

    if (!stats.top_questions.length) {
        addEmptyRow(topQuestionsBody);
    } else {
        stats.top_questions.forEach(item => {
            addRow(topQuestionsBody, [item.question, item.count]);
        });
    }

    if (!stats.recent_errors.length) {
        addEmptyRow(recentErrorsBody);
    } else {
        stats.recent_errors.forEach(item => {
            addRow(
                recentErrorsBody,
                [item.created_at, item.question, item.error || "未知错误"]
            );
        });
    }
}


function renderEvents(result) {
    eventsBody.innerHTML = "";
    adminState.total = result.total;

    eventsSummary.textContent =
        `第 ${adminState.offset + 1}-${adminState.offset + result.items.length} 条，共 ${result.total} 条`;

    if (!result.items.length) {
        addEmptyRow(eventsBody);
    } else {
        result.items.forEach(item => {
            const tokenCount = [
                item.prompt_tokens,
                item.completion_tokens
            ]
                .filter(value => value !== null && value !== undefined)
                .join(" / ");

            addRow(
                eventsBody,
                [
                    item.created_at,
                    item.session_id || "匿名",
                    item.question,
                    item.status === "success" ? "成功" : "失败",
                    formatDuration(item.duration_ms),
                    item.image_count ?? 0,
                    tokenCount || "--"
                ],
                item.status === "success"
                    ? "status-success"
                    : "status-error"
            );
        });
    }

    prevPageButton.disabled =
        adminState.offset <= 0 || !result.items.length;
    nextPageButton.disabled =
        adminState.offset + EVENTS_PAGE_SIZE >= result.total;
}


async function loadEvents() {
    const result = await requestAdminData(
        `/admin/events?limit=${EVENTS_PAGE_SIZE}&offset=${adminState.offset}`
    );
    renderEvents(result);
}


async function loadDashboard() {
    const stats = await requestAdminData(
        `/admin/stats?days=${adminState.days}`
    );
    renderStats(stats);
    await loadEvents();
}


adminForm.addEventListener("submit", async event => {
    event.preventDefault();

    adminState.days = Number(adminDaysSelect.value);
    adminState.offset = 0;
    adminState.total = 0;

    loadDashboardButton.disabled = true;
    loadDashboardButton.textContent = "加载中...";

    try {
        await loadDashboard();
        setNotice("数据加载完成。");
    } catch (error) {
        setNotice(error.message, true);
    } finally {
        loadDashboardButton.disabled = false;
        loadDashboardButton.textContent = "查看数据";
    }
});


adminDaysSelect.addEventListener("change", async () => {
    adminState.days = Number(adminDaysSelect.value);
    adminState.offset = 0;
    adminState.total = 0;

    try {
        await loadDashboard();
        setNotice("数据加载完成。");
    } catch (error) {
        setNotice(error.message, true);
    }
});


prevPageButton.addEventListener("click", async () => {
    adminState.offset = Math.max(
        0,
        adminState.offset - EVENTS_PAGE_SIZE
    );

    try {
        await loadEvents();
    } catch (error) {
        setNotice(error.message, true);
    }
});


nextPageButton.addEventListener("click", async () => {
    if (adminState.offset + EVENTS_PAGE_SIZE < adminState.total) {
        adminState.offset += EVENTS_PAGE_SIZE;
    }

    try {
        await loadEvents();
    } catch (error) {
        setNotice(error.message, true);
    }
});


async function initializeDashboard() {
    adminState.days = Number(adminDaysSelect.value) || 7;
    adminState.offset = 0;
    adminState.total = 0;

    loadDashboardButton.disabled = true;
    loadDashboardButton.textContent = "加载中...";

    try {
        await loadDashboard();
        setNotice("数据加载完成。");
    } catch (error) {
        setNotice(error.message, true);
    } finally {
        loadDashboardButton.disabled = false;
        loadDashboardButton.textContent = "查看数据";
    }
}


initializeDashboard();
