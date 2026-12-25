const chatMessages = document.getElementById("chatMessages");
const threadScroll = document.getElementById("threadScroll");
const questionInput = document.getElementById("questionInput");
const sendButton = document.getElementById("sendButton");
const sendLabel = document.getElementById("sendLabel");
const uploadImageButton = document.getElementById("uploadImageButton");
const imageInput = document.getElementById("imageInput");
const composerAttachments = document.getElementById("composerAttachments");
const composer = document.querySelector(".composer");
const app = document.getElementById("app");
const sidebarScrim = document.getElementById("sidebarScrim");
const collapseSidebar = document.getElementById("collapseSidebar");
const openSidebar = document.getElementById("openSidebar");
const historySearch = document.getElementById("historySearch");
const chatTitle = document.getElementById("chatTitle");
const chatForm = document.getElementById("chatForm");
const newChatBtn = document.getElementById("newChatBtn");
const newTopChatBtn = document.getElementById("newTopChatBtn");
const historyList = document.getElementById("historyList");

const STORAGE_KEY = "qa-bot-chat-history-v1";
const USAGE_SESSION_KEY = "qa-bot-usage-session-v1";

let state = {
    sessions: [],
    currentSessionId: null
};

let isSending = false;
let pendingSessionId = null;
let activeAbortController = null;
let fallbackUsageSessionId = null;
let pendingImages = [];

const MAX_IMAGE_FILE_SIZE = 20 * 1024 * 1024;
const MAX_IMAGE_DATA_URL_SIZE = 5 * 1024 * 1024;
const COPY_ICON_HTML = `
    <svg viewBox="0 0 24 24" aria-hidden="true">
        <rect x="8" y="8" width="12" height="12" rx="2"/>
        <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>
    </svg>
`;
const COPIED_ICON_HTML = `
    <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="m5 12 4 4L19 6"/>
    </svg>
`;
const copyActionTexts = new WeakMap();


// Markdown 渲染配置
if (window.marked) {
    marked.setOptions({
        breaks: true,
        gfm: true
    });
}


// ==================================================
// 本地会话存储
// ==================================================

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
    app.classList.remove("mobile-open");
    questionInput.focus();
}


function deleteSession(sessionId) {
    const session = getSession(sessionId);

    if (!session) {
        return;
    }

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
}


function clearAllSessions() {
    const confirmed = window.confirm(
        "确定清空所有本地历史对话吗？此操作不会影响知识库和服务器数据。"
    );

    if (!confirmed) {
        return;
    }

    state.sessions = [];
    state.currentSessionId = null;
    createSession();
    renderHistoryList();
    renderCurrentSession();
}


// ==================================================
// 页面渲染
// ==================================================

function renderWelcome() {
    const welcome = document.createElement("div");
    welcome.className = "welcome";
    welcome.id = "welcome";

    const mark = document.createElement("div");
    mark.className = "welcome-mark";
    mark.innerHTML = `
        <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M12 3c0 5.4 3.6 9 9 9-5.4 0-9 3.6-9 9 0-5.4-3.6-9-9-9 5.4 0 9-3.6 9-9z"/>
        </svg>
    `;

    const title = document.createElement("h1");
    title.textContent = "今天，想问点什么？";

    const description = document.createElement("p");
    description.textContent = "基于 AI Coding 使用手册，支持安装配置、环境差异和报错截图排查。";

    const promptGrid = document.createElement("div");
    promptGrid.className = "prompt-grid";

    [
        "VSCode 中如何安装 Pi Agent 插件？",
        "Pi Agent 插件安装后如何配置 models.json？",
        "Linux 环境下如何配置 Pi Agent？"
    ].forEach(prompt => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "prompt";
        button.dataset.question = prompt;

        const label = document.createElement("span");
        label.className = "prompt-label";
        label.textContent = prompt;

        const action = document.createElement("span");
        action.className = "prompt-action";
        action.textContent = "试试";

        button.appendChild(label);
        button.appendChild(action);
        promptGrid.appendChild(button);
    });

    welcome.appendChild(mark);
    welcome.appendChild(title);
    welcome.appendChild(description);
    welcome.appendChild(promptGrid);

    chatMessages.appendChild(welcome);
}


function renderCurrentSession() {
    chatMessages.innerHTML = "";

    const session = getCurrentSession();
    chatTitle.textContent = session?.title || "新对话";
    chatMessages.classList.toggle(
        "empty-thread",
        !session || session.messages.length === 0
    );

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

    if (isSending && pendingSessionId === session.id) {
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

    const keyword = historySearch.value.trim().toLowerCase();
    const sessions = [...state.sessions]
        .sort((a, b) => b.updatedAt - a.updatedAt)
        .filter(session => {
            if (!keyword) {
                return true;
            }

            return (
                session.title.toLowerCase().includes(keyword)
                || session.messages.some(message => {
                    return String(message.content || "")
                        .toLowerCase()
                        .includes(keyword);
                })
            );
        });

    if (sessions.length === 0) {
        const empty = document.createElement("div");
        empty.className = "history-empty";
        empty.textContent = keyword ? "没有找到对话" : "暂无历史对话";
        historyList.appendChild(empty);
        return;
    }

    const today = [];
    const recent = [];
    const todayText = new Date().toDateString();

    sessions.forEach(session => {
        const group = (
            new Date(session.updatedAt).toDateString() === todayText
                ? today
                : recent
        );
        group.push(session);
    });

    [
        ["今天", today],
        ["近期", recent]
    ].forEach(([label, group]) => {
        if (group.length === 0) {
            return;
        }

        const groupElement = document.createElement("div");
        groupElement.className = "session-group";

        const groupLabel = document.createElement("div");
        groupLabel.className = "group-label";
        groupLabel.textContent = label;
        groupElement.appendChild(groupLabel);

        group.forEach(session => {
            const item = document.createElement("div");
            item.className = "session-row";

            if (session.id === state.currentSessionId) {
                item.classList.add("active");
            }

            item.dataset.sessionId = session.id;

            const main = document.createElement("button");
            main.type = "button";
            main.className = "session-select";
            main.innerHTML = `
                <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M20 11.5a7.6 7.6 0 0 1-8 7.5 9 9 0 0 1-3.2-.6L4 20l1.4-4.3A7.4 7.4 0 0 1 4 11.5 7.6 7.6 0 0 1 12 4a7.6 7.6 0 0 1 8 7.5Z"/>
                </svg>
            `;

            const title = document.createElement("span");
            title.className = "session-name";
            title.textContent = session.title || "新对话";
            main.appendChild(title);

            const deleteButton = document.createElement("button");
            deleteButton.type = "button";
            deleteButton.className = "session-options";
            deleteButton.title = "删除这个对话";
            deleteButton.ariaLabel = "删除这个对话";
            deleteButton.dataset.sessionId = session.id;
            deleteButton.innerHTML = `
                <svg viewBox="0 0 24 24" aria-hidden="true">
                    <circle cx="5" cy="12" r="1"/>
                    <circle cx="12" cy="12" r="1"/>
                    <circle cx="19" cy="12" r="1"/>
                </svg>
            `;

            item.appendChild(main);
            item.appendChild(deleteButton);
            groupElement.appendChild(item);
        });

        historyList.appendChild(groupElement);
    });
}


function createCopyAction(text) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "icon-button";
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

    const meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent = "你";

    const normalizedUploadedImages = normalizeUploadedImages(uploadedImages);
    let imageBox = null;

    if (normalizedUploadedImages.length > 0) {
        imageBox = document.createElement("div");
        imageBox.className = "uploaded-images";

        normalizedUploadedImages.forEach((image, index) => {
            const img = document.createElement("img");
            img.src = image.dataUrl;
            img.alt = image.name || `用户上传图片 ${index + 1}`;
            imageBox.appendChild(img);
        });

    }

    const bubble = document.createElement("div");
    bubble.className = "user-bubble";
    bubble.textContent = question || "请分析这张图片";

    const actions = document.createElement("div");
    actions.className = "message-actions";
    actions.appendChild(
        createCopyAction(question || "请分析这张图片")
    );

    message.appendChild(meta);
    message.appendChild(bubble);
    if (imageBox) {
        message.appendChild(imageBox);
    }
    message.appendChild(actions);

    chatMessages.appendChild(message);
    scrollToBottom();
}


function addAssistantMessage(answer, isError = false) {
    const message = document.createElement("div");
    message.className = "message assistant";

    const head = document.createElement("div");
    head.className = "assistant-head";
    head.innerHTML = `
        <span class="assistant-avatar" aria-hidden="true">
            <svg viewBox="0 0 24 24">
                <path d="M12 3c0 5.4 3.6 9 9 9-5.4 0-9 3.6-9 9 0-5.4-3.6-9-9-9 5.4 0 9-3.6 9-9z"/>
            </svg>
        </span>
        <span class="assistant-name">Knowledge AI</span>
        <span class="assistant-caption">手册问答</span>
    `;

    const content = document.createElement("div");
    content.className = "assistant-content";

    if (isError) {
        content.classList.add("error-text");
        content.textContent = answer;
    } else if (window.marked && window.DOMPurify) {
        content.innerHTML = DOMPurify.sanitize(
            marked.parse(answer || "模型没有返回回答。")
        );
    } else {
        content.textContent = answer || "模型没有返回回答。";
    }

    const actions = document.createElement("div");
    actions.className = "message-actions";
    actions.appendChild(
        createCopyAction(answer || "模型没有返回回答。")
    );

    message.appendChild(head);
    message.appendChild(content);
    message.appendChild(actions);

    chatMessages.appendChild(message);
    scrollToBottom();
}


function addLoadingMessage() {
    const loading = document.createElement("div");
    loading.className = "message assistant";
    loading.id = "loadingMessage";

    const head = document.createElement("div");
    head.className = "assistant-head";
    head.innerHTML = `
        <span class="assistant-avatar" aria-hidden="true">
            <svg viewBox="0 0 24 24">
                <path d="M12 3c0 5.4 3.6 9 9 9-5.4 0-9 3.6-9 9 0-5.4-3.6-9-9-9 5.4 0 9-3.6 9-9z"/>
            </svg>
        </span>
        <span class="assistant-name">Knowledge AI</span>
        <span class="assistant-caption">正在检索手册</span>
    `;

    const content = document.createElement("div");
    content.className = "assistant-content";

    const typing = document.createElement("span");
    typing.className = "typing";
    typing.innerHTML = "<i></i><i></i><i></i>";

    content.appendChild(typing);
    loading.appendChild(head);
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
    threadScroll.scrollTop = threadScroll.scrollHeight;
}


function resizeQuestionInput() {
    questionInput.style.height = "auto";
    questionInput.style.height =
        Math.min(questionInput.scrollHeight, 180) + "px";
}


function updateComposerState() {
    const hasQuestion = Boolean(questionInput.value.trim());
    const hasImage = pendingImages.length > 0;

    sendButton.dataset.state = isSending ? "loading" : "idle";
    sendButton.disabled = !isSending && !hasQuestion && !hasImage;
    sendLabel.textContent = isSending ? "停止" : "发送";
    sendButton.setAttribute(
        "aria-label",
        isSending ? "停止生成" : "发送问题"
    );
    sendButton.title = isSending ? "停止生成" : "发送问题";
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


// ==================================================
// 问答请求
// ==================================================

async function sendQuestion(question) {
    question = String(question || "").trim();
    const uploadedImages = normalizeUploadedImages(pendingImages);

    if (!question && uploadedImages.length > 0) {
        question = "请分析这张报错图片，说明可能原因并给出处理步骤。";
    }

    if (!question || isSending) {
        return;
    }

    const session = ensureCurrentSession();
    const sessionId = session.id;
    const abortController = new AbortController();

    isSending = true;
    pendingSessionId = sessionId;
    activeAbortController = abortController;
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
                images: uploadedImages.map(image => image.dataUrl)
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
            addAssistantMessage(errorMessage.content, true);
        }
    } finally {
        if (activeAbortController === abortController) {
            activeAbortController = null;
            isSending = false;
            pendingSessionId = null;
        }

        updateComposerState();
        questionInput.focus();
    }
}


// ==================================================
// 事件绑定
// ==================================================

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
    if (isSending) {
        activeAbortController?.abort();
        return;
    }

    sendQuestion(questionInput.value);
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


chatForm.addEventListener("submit", event => {
    event.preventDefault();
});


composer.addEventListener("dragover", event => {
    event.preventDefault();
    composer.classList.add("drag-over");
});


composer.addEventListener("dragleave", () => {
    composer.classList.remove("drag-over");
});

composer.addEventListener("drop", event => {
    event.preventDefault();
    composer.classList.remove("drag-over");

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

    const promptButton = event.target.closest(".prompt");

    if (promptButton) {
        sendQuestion(promptButton.dataset.question);
    }
});


historyList.addEventListener("click", event => {
    const deleteButton = event.target.closest(".session-options");

    if (deleteButton) {
        deleteSession(deleteButton.dataset.sessionId);
        return;
    }

    const item = event.target.closest(".session-select");

    if (item) {
        switchSession(item.closest(".session-row").dataset.sessionId);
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
    app.classList.remove("mobile-open");
    app.classList.remove("sidebar-closed");
    renderHistoryList();
    renderCurrentSession();
    questionInput.focus();
}


newChatBtn.addEventListener("click", startNewChat);
newTopChatBtn.addEventListener("click", startNewChat);

historySearch.addEventListener("input", renderHistoryList);

collapseSidebar.addEventListener("click", () => {
    if (window.innerWidth <= 680) {
        app.classList.remove("mobile-open");
    } else {
        app.classList.add("sidebar-closed");
    }
});

openSidebar.addEventListener("click", () => {
    if (window.innerWidth <= 680) {
        app.classList.toggle("mobile-open");
    } else {
        app.classList.remove("sidebar-closed");
    }
});

sidebarScrim.addEventListener("click", () => {
    app.classList.remove("mobile-open");
});

document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();

        if (window.innerWidth <= 680) {
            app.classList.add("mobile-open");
        } else {
            app.classList.remove("sidebar-closed");
        }

        historySearch.focus();
    }

    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "n") {
        event.preventDefault();
        startNewChat();
    }
});


// ==================================================
// 初始化
// ==================================================

loadState();

if (!getCurrentSession()) {
    createSession();
}

renderHistoryList();
renderCurrentSession();
resizeQuestionInput();
updateComposerState();
