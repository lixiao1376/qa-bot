const chatMessages = document.getElementById("chatMessages");
const questionInput = document.getElementById("questionInput");
const sendButton = document.getElementById("sendButton");
const uploadImageButton = document.getElementById("uploadImageButton");
const imageInput = document.getElementById("imageInput");
const composerAttachments = document.getElementById("composerAttachments");
const inputBox = document.querySelector(".input-box");
const chatForm = document.getElementById("chatForm");
const newChatBtn = document.getElementById("newChatBtn");
const historyList = document.getElementById("historyList");
const clearHistoryBtn = document.getElementById("clearHistoryBtn");

const STORAGE_KEY = "qa-bot-chat-history-v1";
const USAGE_SESSION_KEY = "qa-bot-usage-session-v1";

let state = {
    sessions: [],
    currentSessionId: null
};

const generatingSessionIds = new Set();
const activeAbortControllers = new Map();
let fallbackUsageSessionId = null;
let pendingImages = [];

const MAX_IMAGE_FILE_SIZE = 20 * 1024 * 1024;
const MAX_IMAGE_DATA_URL_SIZE = 5 * 1024 * 1024;
const MAX_HISTORY_MESSAGES = 200;
const MAX_HISTORY_MESSAGE_CHARS = 8000;
const MAX_HISTORY_TOTAL_CHARS = 120000;

const COPY_ICON_HTML = `
    <svg viewBox="0 0 24 24" aria-hidden="true">
        <rect x="8" y="8" width="12" height="12" rx="2" />
        <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
    </svg>
`;

const COPIED_ICON_HTML = `
    <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="m5 12 4 4L19 6" />
    </svg>
`;

const copyActionTexts = new WeakMap();


if (window.marked) {
    marked.setOptions({
        breaks: true,
        gfm: true
    });
}


function createSessionId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
        return window.crypto.randomUUID();
    }

    return `session-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}


function getUsageSessionId() {
    try {
        let usageSessionId = window.localStorage.getItem(USAGE_SESSION_KEY);

        if (!usageSessionId) {
            usageSessionId = createSessionId();
            window.localStorage.setItem(USAGE_SESSION_KEY, usageSessionId);
        }

        return usageSessionId;
    } catch (error) {
        if (!fallbackUsageSessionId) {
            fallbackUsageSessionId = createSessionId();
        }

        return fallbackUsageSessionId;
    }
}


function normalizeImages(images) {
    if (!Array.isArray(images)) {
        return [];
    }

    return images
        .filter(image => image && typeof image === "object")
        .map(image => ({
            id: image.id || "",
            filename: image.filename || "",
            url: image.url || "",
            description: image.description || "",
            score: image.score || 0,
            section: image.section || "",
            subsection: image.subsection || "",
            heading_path: Array.isArray(image.heading_path)
                ? image.heading_path
                : []
        }));
}


function normalizeUploadedImages(images) {
    if (!Array.isArray(images)) {
        return [];
    }

    return images
        .filter(image => image && typeof image === "object")
        .map(image => ({
            dataUrl: String(image.dataUrl || ""),
            name: String(image.name || "图片")
        }))
        .filter(image => image.dataUrl.startsWith("data:image/"));
}


function loadState() {
    try {
        const saved = window.localStorage.getItem(STORAGE_KEY);

        if (!saved) {
            return;
        }

        const parsed = JSON.parse(saved);

        if (
            !parsed
            || !Array.isArray(parsed.sessions)
            || typeof parsed.currentSessionId !== "string"
        ) {
            return;
        }

        parsed.sessions = parsed.sessions
            .filter(item => item && typeof item === "object")
            .map(item => ({
                id: String(item.id || createSessionId()),
                title: String(item.title || "新对话"),
                createdAt: Number(item.createdAt) || Date.now(),
                updatedAt: Number(item.updatedAt) || Date.now(),
                messages: Array.isArray(item.messages)
                    ? item.messages
                        .filter(message => message && typeof message === "object")
                        .map(message => ({
                            role: message.role === "user" ? "user" : "assistant",
                            content: String(message.content || ""),
                            images: normalizeImages(message.images),
                            uploadedImages: normalizeUploadedImages(
                                message.uploadedImages
                            ),
                            isError: Boolean(message.isError)
                        }))
                    : []
            }));

        state = parsed;

        if (
            state.currentSessionId
            && !state.sessions.some(item => item.id === state.currentSessionId)
        ) {
            state.currentSessionId = null;
        }
    } catch (error) {
        console.warn("读取本地对话记录失败：", error);
    }
}


function saveState() {
    try {
        window.localStorage.setItem(
            STORAGE_KEY,
            JSON.stringify(state)
        );
    } catch (error) {
        console.warn("保存本地对话记录失败：", error);
    }
}


function abortSessionRequest(sessionId) {
    const activeAbortController = activeAbortControllers.get(sessionId);

    if (activeAbortController) {
        activeAbortController.abort();
    }
}


function getSession(sessionId) {
    return state.sessions.find(item => item.id === sessionId) || null;
}


function getCurrentSession() {
    return getSession(state.currentSessionId);
}


function createSession() {
    const now = Date.now();
    const session = {
        id: createSessionId(),
        title: "新对话",
        createdAt: now,
        updatedAt: now,
        messages: []
    };

    state.sessions.unshift(session);
    state.currentSessionId = session.id;
    saveState();

    return session;
}


function ensureCurrentSession() {
    let session = getCurrentSession();

    if (!session) {
        session = createSession();
    }

    return session;
}


function appendMessageToSession(sessionId, message) {
    const session = getSession(sessionId);

    if (!session) {
        return;
    }

    session.messages.push({
        role: message.role === "user" ? "user" : "assistant",
        content: String(message.content || ""),
        images: normalizeImages(message.images),
        uploadedImages: normalizeUploadedImages(message.uploadedImages),
        isError: Boolean(message.isError)
    });

    session.updatedAt = Date.now();

    if (
        session.title === "新对话"
        && message.role === "user"
        && message.content
    ) {
        session.title = message.content;
    }

    saveState();
    renderHistoryList();
}


function switchSession(sessionId) {
    const session = getSession(sessionId);

    if (!session) {
        return;
    }

    state.currentSessionId = sessionId;
    saveState();
    renderHistoryList();
    renderCurrentSession();
    updateComposerState();
    questionInput.focus();
}


function deleteSession(sessionId) {
    const session = getSession(sessionId);

    if (!session) {
        return;
    }

    abortSessionRequest(sessionId);
    state.sessions = state.sessions.filter(item => item.id !== sessionId);

    if (state.currentSessionId === sessionId) {
        const nextSession = state.sessions[0];
        state.currentSessionId = nextSession
            ? nextSession.id
            : null;

        if (!nextSession) {
            createSession();
        }
    }

    saveState();
    renderHistoryList();
    renderCurrentSession();
    updateComposerState();
}


function clearAllSessions() {
    const confirmed = window.confirm(
        "确定清空所有本地历史对话吗？此操作不会影响知识库和服务器数据。"
    );

    if (!confirmed) {
        return;
    }

    [...activeAbortControllers.keys()].forEach(abortSessionRequest);
    state.sessions = [];
    state.currentSessionId = null;
    createSession();
    renderHistoryList();
    renderCurrentSession();
    updateComposerState();
}


function renderWelcome() {
    const welcome = document.createElement("div");
    welcome.className = "welcome-container";
    welcome.id = "welcome";
    welcome.innerHTML = `
        <h1>有什么可以帮忙？</h1>
        <p>
            基于 AI Coding 编程使用手册，支持 Codex、Pi Agent、
            VSCode 配置和常见问题排查。
        </p>
        <div class="suggestions">
            <button
                type="button"
                class="suggestion-btn"
                data-question="VSCode 中如何安装 Pi Agent 插件？"
            >
                如何安装 Pi Agent 插件？
            </button>
            <button
                type="button"
                class="suggestion-btn"
                data-question="Pi Agent 插件安装后如何配置 models.json？"
            >
                如何配置 models.json？
            </button>
            <button
                type="button"
                class="suggestion-btn"
                data-question="Linux 环境下如何配置 Pi Agent？"
            >
                Linux 环境如何配置？
            </button>
        </div>
    `;

    chatMessages.appendChild(welcome);
}


function renderCurrentSession() {
    chatMessages.innerHTML = "";

    const session = getCurrentSession();

    if (!session || session.messages.length === 0) {
        renderWelcome();
        return;
    }

    session.messages.forEach(message => {
        if (message.role === "user") {
            addUserMessage(
                message.content,
                message.uploadedImages
            );
        } else {
            addAssistantMessage(
                message.content,
                message.isError
            );
        }
    });

    if (generatingSessionIds.has(session.id)) {
        addLoadingMessage();
    }
}


function formatHistoryTime(timestamp) {
    const date = new Date(timestamp);
    const now = new Date();
    const sameDay = date.toDateString() === now.toDateString();

    const hours = String(date.getHours()).padStart(2, "0");
    const minutes = String(date.getMinutes()).padStart(2, "0");

    if (sameDay) {
        return `${hours}:${minutes}`;
    }

    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");

    return `${month}-${day} ${hours}:${minutes}`;
}


function renderHistoryList() {
    historyList.innerHTML = "";

    if (state.sessions.length === 0) {
        const empty = document.createElement("div");
        empty.className = "history-empty";
        empty.textContent = "暂无历史对话";
        historyList.appendChild(empty);
        return;
    }

    const sortedSessions = [...state.sessions].sort(
        (a, b) => b.updatedAt - a.updatedAt
    );

    sortedSessions.forEach(session => {
        const item = document.createElement("div");
        item.className = "history-item";

        if (session.id === state.currentSessionId) {
            item.classList.add("active");
        }

        item.dataset.sessionId = session.id;

        const main = document.createElement("button");
        main.type = "button";
        main.className = "history-item-main";

        const title = document.createElement("span");
        title.className = "history-title";
        title.textContent = session.title || "新对话";

        const time = document.createElement("span");
        time.className = "history-time";
        time.textContent = formatHistoryTime(session.updatedAt);

        main.appendChild(title);
        main.appendChild(time);

        const deleteButton = document.createElement("button");
        deleteButton.type = "button";
        deleteButton.className = "delete-history-btn";
        deleteButton.textContent = "删除";
        deleteButton.title = "删除这个对话";
        deleteButton.dataset.sessionId = session.id;

        item.appendChild(main);
        item.appendChild(deleteButton);
        historyList.appendChild(item);
    });
}


function createCopyAction(text) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy-btn";
    button.title = "复制内容";
    button.ariaLabel = "复制内容";
    button.dataset.copyAction = "true";
    copyActionTexts.set(button, text);
    button.innerHTML = COPY_ICON_HTML;

    return button;
}


async function copyTextToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (error) {
            console.warn("Clipboard API 复制失败，使用备用方案：", error);
        }
    }

    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.left = "-9999px";
    textarea.style.top = "0";
    document.body.appendChild(textarea);
    textarea.select();

    try {
        return document.execCommand("copy");
    } catch (error) {
        console.warn("复制失败：", error);
        return false;
    } finally {
        textarea.remove();
    }
}


async function handleCopyAction(button) {
    const text = copyActionTexts.get(button) || "";
    const copied = await copyTextToClipboard(text);

    if (copied) {
        button.classList.add("copied");
        button.title = "已复制";
        button.ariaLabel = "已复制";
        button.innerHTML = COPIED_ICON_HTML;

        setTimeout(() => {
            button.classList.remove("copied");
            button.title = "复制内容";
            button.ariaLabel = "复制内容";
            button.innerHTML = COPY_ICON_HTML;
        }, 1200);
    } else {
        button.classList.add("copy-failed");
        button.title = "复制失败";
        button.ariaLabel = "复制失败";
    }
}


function addUserMessage(question, uploadedImages = []) {
    const message = document.createElement("div");
    message.className = "message user";

    const content = document.createElement("div");
    content.className = "message-content";

    const normalizedUploadedImages = normalizeUploadedImages(uploadedImages);

    if (normalizedUploadedImages.length > 0) {
        const imageBox = document.createElement("div");
        imageBox.className = "uploaded-images";

        normalizedUploadedImages.forEach((image, index) => {
            const img = document.createElement("img");
            img.src = image.dataUrl;
            img.alt = image.name || `用户上传图片 ${index + 1}`;
            imageBox.appendChild(img);
        });

        content.appendChild(imageBox);
    }

    const text = document.createElement("div");
    text.className = "message-text";
    text.textContent = question || "请分析这张图片";
    content.appendChild(text);

    const actions = document.createElement("div");
    actions.className = "message-actions";
    actions.appendChild(
        createCopyAction(question || "请分析这张图片")
    );

    content.appendChild(actions);
    message.appendChild(content);
    chatMessages.appendChild(message);
    scrollToBottom();
}


function addAssistantMessage(answer, isError = false) {
    const message = document.createElement("div");
    message.className = "message assistant";

    const content = document.createElement("div");
    content.className = "message-content";

    const answerBox = document.createElement("div");
    answerBox.className = "message-text";

    if (isError) {
        answerBox.classList.add("error-text");
        answerBox.textContent = answer;
    } else if (window.marked && window.DOMPurify) {
        answerBox.innerHTML = DOMPurify.sanitize(
            marked.parse(answer || "模型没有返回回答。")
        );
    } else {
        answerBox.textContent = answer || "模型没有返回回答。";
    }

    content.appendChild(answerBox);

    const actions = document.createElement("div");
    actions.className = "message-actions";
    actions.appendChild(
        createCopyAction(answer || "模型没有返回回答。")
    );

    content.appendChild(actions);
    message.appendChild(content);
    chatMessages.appendChild(message);
    scrollToBottom();
}


function addLoadingMessage() {
    const loading = document.createElement("div");
    loading.className = "message assistant";
    loading.id = "loadingMessage";

    const content = document.createElement("div");
    content.className = "message-content";

    const text = document.createElement("div");
    text.className = "loading-text";
    text.textContent = "正在检索手册";

    const dots = document.createElement("span");
    dots.className = "loading-dots";
    dots.innerHTML = "<span></span><span></span><span></span>";

    text.appendChild(dots);
    content.appendChild(text);
    loading.appendChild(content);
    chatMessages.appendChild(loading);
    scrollToBottom();
}


function removeLoadingMessage() {
    const loading = document.getElementById("loadingMessage");

    if (loading) {
        loading.remove();
    }
}


function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
}


function resizeQuestionInput() {
    questionInput.style.height = "auto";
    questionInput.style.height =
        Math.min(questionInput.scrollHeight, 180) + "px";
}


function updateComposerState() {
    const hasQuestion = Boolean(questionInput.value.trim());
    const hasImage = pendingImages.length > 0;
    const isCurrentSessionSending = generatingSessionIds.has(
        state.currentSessionId
    );

    sendButton.dataset.state = isCurrentSessionSending ? "loading" : "idle";
    sendButton.disabled = !isCurrentSessionSending && !hasQuestion && !hasImage;
    sendButton.setAttribute(
        "aria-label",
        isCurrentSessionSending ? "停止生成" : "发送问题"
    );
    sendButton.title = isCurrentSessionSending ? "停止生成" : "发送问题";
}


function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();

        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error("读取图片失败"));
        reader.readAsDataURL(file);
    });
}


function loadImage(dataUrl) {
    return new Promise((resolve, reject) => {
        const image = new Image();

        image.onload = () => resolve(image);
        image.onerror = () => reject(new Error("图片解析失败"));
        image.src = dataUrl;
    });
}


function canvasToBlob(canvas) {
    return new Promise((resolve, reject) => {
        canvas.toBlob(
            blob => {
                if (blob) {
                    resolve(blob);
                    return;
                }

                reject(new Error("图片压缩失败"));
            },
            "image/jpeg",
            0.92
        );
    });
}


async function normalizeImageFile(file) {
    const allowedTypes = [
        "image/png",
        "image/jpeg",
        "image/webp"
    ];

    if (!allowedTypes.includes(file.type)) {
        throw new Error("仅支持 PNG、JPG、WebP 图片");
    }

    if (file.size > MAX_IMAGE_FILE_SIZE) {
        throw new Error("图片不能超过 20MB");
    }

    const originalDataUrl = await readFileAsDataUrl(file);
    const image = await loadImage(originalDataUrl);

    const maxSide = 1600;
    const scale = Math.min(
        1,
        maxSide / Math.max(image.width, image.height)
    );
    const width = Math.max(1, Math.round(image.width * scale));
    const height = Math.max(1, Math.round(image.height * scale));

    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;

    const context = canvas.getContext("2d");
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, width, height);
    context.drawImage(image, 0, 0, width, height);

    const blob = await canvasToBlob(canvas);

    if (blob.size > MAX_IMAGE_DATA_URL_SIZE) {
        throw new Error("图片压缩后仍然过大");
    }

    const dataUrl = await readFileAsDataUrl(
        new File([blob], file.name || "image.jpg", { type: "image/jpeg" })
    );

    return {
        dataUrl,
        name: file.name || "图片"
    };
}


async function addImageFiles(files) {
    for (const file of files) {
        try {
            const image = await normalizeImageFile(file);
            pendingImages.push(image);
        } catch (error) {
            console.warn("添加图片失败：", error.message);
        }
    }

    renderPendingImages();
    updateComposerState();
}


function renderPendingImages() {
    composerAttachments.innerHTML = "";

    pendingImages.forEach((image, index) => {
        const card = document.createElement("div");
        card.className = "attachment-card";

        const preview = document.createElement("img");
        preview.src = image.dataUrl;
        preview.alt = image.name;

        const removeButton = document.createElement("button");
        removeButton.type = "button";
        removeButton.className = "attachment-remove-btn";
        removeButton.textContent = "×";
        removeButton.title = "移除图片";
        removeButton.dataset.index = index;

        card.appendChild(preview);
        card.appendChild(removeButton);
        composerAttachments.appendChild(card);
    });

    composerAttachments.classList.toggle(
        "has-images",
        pendingImages.length > 0
    );
}


function clearPendingImages() {
    pendingImages = [];
    renderPendingImages();
}


function buildSessionHistory(session) {
    if (!session || !Array.isArray(session.messages)) {
        return [];
    }

    const selected = [];
    let totalChars = 0;

    for (
        let index = session.messages.length - 1;
        index >= 0 && selected.length < MAX_HISTORY_MESSAGES;
        index--
    ) {
        const message = session.messages[index];

        if (
            !message
            || message.isError
            || message.content === "已停止生成。"
        ) {
            continue;
        }

        const content = String(message.content || "").trim();

        if (!content) {
            continue;
        }

        const truncatedContent = content.slice(
            0,
            MAX_HISTORY_MESSAGE_CHARS
        );

        if (
            totalChars + truncatedContent.length
            > MAX_HISTORY_TOTAL_CHARS
        ) {
            break;
        }

        selected.unshift({
            role: message.role === "user" ? "user" : "assistant",
            content: truncatedContent
        });
        totalChars += truncatedContent.length;
    }

    return selected;
}


async function sendQuestion(question) {
    question = String(question || "").trim();
    const uploadedImages = normalizeUploadedImages(pendingImages);

    if (!question && uploadedImages.length > 0) {
        question = "请分析这张报错图片，说明可能原因并给出处理步骤。";
    }

    const session = ensureCurrentSession();
    const sessionId = session.id;

    if (!question || generatingSessionIds.has(sessionId)) {
        return;
    }

    const abortController = new AbortController();
    const history = buildSessionHistory(session);

    generatingSessionIds.add(sessionId);
    activeAbortControllers.set(sessionId, abortController);
    updateComposerState();

    const welcome = document.getElementById("welcome");

    if (welcome) {
        welcome.remove();
    }

    addUserMessage(question, uploadedImages);
    appendMessageToSession(sessionId, {
        role: "user",
        content: question,
        uploadedImages
    });

    questionInput.value = "";
    clearPendingImages();
    resizeQuestionInput();
    updateComposerState();
    addLoadingMessage();

    try {
        const response = await fetch("/ask", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-Session-ID": getUsageSessionId()
            },
            body: JSON.stringify({
                question,
                images: uploadedImages.map(image => image.dataUrl),
                history
            }),
            signal: abortController.signal
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.detail || "服务器请求失败");
        }

        if (!result.success) {
            throw new Error("问答处理失败");
        }

        const assistantMessage = {
            role: "assistant",
            content: result.answer || "模型没有返回回答。",
            images: normalizeImages(result.images || [])
        };

        appendMessageToSession(sessionId, assistantMessage);

        if (state.currentSessionId === sessionId) {
            removeLoadingMessage();
            addAssistantMessage(assistantMessage.content);
        }
    } catch (error) {
        const isAborted = error.name === "AbortError";
        const errorMessage = {
            role: "assistant",
            content: isAborted
                ? "已停止生成。"
                : `请求失败：${error.message}`,
            isError: !isAborted
        };

        appendMessageToSession(sessionId, errorMessage);

        if (state.currentSessionId === sessionId) {
            removeLoadingMessage();
            addAssistantMessage(errorMessage.content, !isAborted);
        }
    } finally {
        activeAbortControllers.delete(sessionId);
        generatingSessionIds.delete(sessionId);

        updateComposerState();

        if (state.currentSessionId === sessionId) {
            questionInput.focus();
        }
    }
}


questionInput.addEventListener("keydown", event => {
    if (event.isComposing) {
        return;
    }

    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendQuestion(questionInput.value);
    }
});


questionInput.addEventListener("input", () => {
    resizeQuestionInput();
    updateComposerState();
});


sendButton.addEventListener("click", () => {
    const activeAbortController = activeAbortControllers.get(
        state.currentSessionId
    );

    if (activeAbortController) {
        activeAbortController.abort();
        return;
    }

    sendQuestion(questionInput.value);
});


chatForm.addEventListener("submit", event => {
    event.preventDefault();

    if (!generatingSessionIds.has(state.currentSessionId)) {
        sendQuestion(questionInput.value);
    }
});


uploadImageButton.addEventListener("click", () => {
    imageInput.click();
});


imageInput.addEventListener("change", async () => {
    await addImageFiles(Array.from(imageInput.files || []));
    imageInput.value = "";
});


questionInput.addEventListener("paste", event => {
    const files = Array.from(
        event.clipboardData?.files || []
    ).filter(file => file.type.startsWith("image/"));

    if (files.length > 0) {
        event.preventDefault();
        addImageFiles(files);
    }
});


inputBox.addEventListener("dragover", event => {
    event.preventDefault();
    inputBox.classList.add("drag-over");
});


inputBox.addEventListener("dragleave", () => {
    inputBox.classList.remove("drag-over");
});


inputBox.addEventListener("drop", event => {
    event.preventDefault();
    inputBox.classList.remove("drag-over");

    const files = Array.from(
        event.dataTransfer?.files || []
    ).filter(file => file.type.startsWith("image/"));

    if (files.length > 0) {
        addImageFiles(files);
    }
});


composerAttachments.addEventListener("click", event => {
    const removeButton = event.target.closest(".attachment-remove-btn");

    if (!removeButton) {
        return;
    }

    const index = Number(removeButton.dataset.index);
    pendingImages.splice(index, 1);
    renderPendingImages();
    updateComposerState();
});


chatMessages.addEventListener("click", event => {
    const copyButton = event.target.closest("[data-copy-action]");

    if (copyButton) {
        handleCopyAction(copyButton);
        return;
    }

    const suggestionButton = event.target.closest(".suggestion-btn");

    if (suggestionButton) {
        sendQuestion(suggestionButton.dataset.question);
    }
});


historyList.addEventListener("click", event => {
    const deleteButton = event.target.closest(".delete-history-btn");

    if (deleteButton) {
        deleteSession(deleteButton.dataset.sessionId);
        return;
    }

    const item = event.target.closest(".history-item-main");

    if (item) {
        switchSession(item.closest(".history-item").dataset.sessionId);
    }
});


function startNewChat() {
    const current = getCurrentSession();

    if (current && current.messages.length === 0) {
        questionInput.value = "";
        clearPendingImages();
        resizeQuestionInput();
        updateComposerState();
        questionInput.focus();
        return;
    }

    createSession();
    clearPendingImages();
    renderHistoryList();
    renderCurrentSession();
    updateComposerState();
    questionInput.focus();
}


newChatBtn.addEventListener("click", startNewChat);
clearHistoryBtn.addEventListener("click", clearAllSessions);


loadState();

if (!getCurrentSession()) {
    createSession();
}

renderHistoryList();
renderCurrentSession();
resizeQuestionInput();
updateComposerState();
