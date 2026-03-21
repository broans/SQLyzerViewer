// Theme and Palette toggle
(() => {
    const themeToggle = document.getElementById("theme-toggle");
    const paletteSelect = document.getElementById("palette-select");
    const root = document.documentElement;

    // Theme
    const getStoredTheme = () => localStorage.getItem("theme");
    const setStoredTheme = (theme) => localStorage.setItem("theme", theme);

    const applyTheme = (theme) => {
        root.setAttribute("data-theme", theme);
    };

    const initTheme = () => {
        const stored = getStoredTheme();
        if (stored) {
            applyTheme(stored);
        } else {
            applyTheme("light");
        }
    };

    initTheme();

    if (themeToggle) {
        themeToggle.addEventListener("click", () => {
            const current = root.getAttribute("data-theme");
            const next = current === "dark" ? "light" : "dark";
            applyTheme(next);
            setStoredTheme(next);
        });
    }

    // Palette
    const getStoredPalette = () => localStorage.getItem("palette");
    const setStoredPalette = (palette) => localStorage.setItem("palette", palette);

    const applyPalette = (palette) => {
        if (palette) {
            root.setAttribute("data-palette", palette);
        } else {
            root.removeAttribute("data-palette");
        }
    };

    const initPalette = () => {
        const stored = getStoredPalette();
        if (stored) {
            applyPalette(stored);
            if (paletteSelect) {
                paletteSelect.value = stored;
            }
        }
    };

    initPalette();

    if (paletteSelect) {
        paletteSelect.addEventListener("change", () => {
            const palette = paletteSelect.value;
            applyPalette(palette);
            setStoredPalette(palette);
        });
    }
})();

// Main viewer
(() => {
    const dbName = document.body.dataset.db;
    if (!dbName) {
        return;
    }

    const fileSelect = document.getElementById("file-select");
    const unitSelect = document.getElementById("unit-select");
    const unitWindowPrev = document.getElementById("unit-window-prev");
    const unitWindowNext = document.getElementById("unit-window-next");
    const unitWindowLabel = document.getElementById("unit-window-label");
    const unitJumpInput = document.getElementById("unit-jump-input");
    const unitJumpGo = document.getElementById("unit-jump-go");
    const hexRows = document.getElementById("hex-rows");
    const metaBox = document.getElementById("meta");
    const addressToggle = document.getElementById("address-toggle");
    const infoBox = document.getElementById("info-box");
    const infoBoxEmpty = infoBox?.querySelector(".info-box-empty");
    const infoBoxContent = infoBox?.querySelector(".info-box-content");
    const infoType = document.getElementById("info-type");
    const infoTitle = document.getElementById("info-title");
    const infoValue = document.getElementById("info-value");
    const infoRange = document.getElementById("info-range");
    const infoAddress = document.getElementById("info-address");
    let addressMode = "local-hex";
    let cachedRows = [];
    let cachedMeta = {};
    let unitWindowOffset = 0;
    let currentUnitMeta = {};
    const UNIT_WINDOW_LIMIT = 200;

    // Label map for event delegation
    let labelMap = {};
    // Track current label to skip redundant updates
    let currentLabelKey = null;

    // Virtual scrolling state
    const ROW_HEIGHT = 25; // Approximate row height in pixels
    const BUFFER_ROWS = 10; // Extra rows to render above/below viewport
    let innerContainer = null;
    let lastRenderedRange = { start: -1, end: -1 };

    const showInfoBox = (labelKey) => {
        if (!infoBox) return;
        if (labelKey === currentLabelKey) return;
        currentLabelKey = labelKey;

        const label = labelMap[labelKey];
        if (label && label.title && label.start !== null) {
            infoBoxEmpty.style.display = "none";
            infoBoxContent.style.display = "flex";
            infoType.textContent = label.type || "Data";
            infoType.style.display = label.type ? "inline-block" : "none";
            infoTitle.textContent = label.title;

            // Display converted value if available
            if (label.value !== null && label.value !== undefined) {
                infoValue.textContent = `Value: ${label.value}`;
                infoValue.style.display = "block";
            } else {
                infoValue.style.display = "none";
            }

            const startHex = `0x${label.start.toString(16).padStart(4, "0")}`;
            const endHex = `0x${label.end.toString(16).padStart(4, "0")}`;
            const length = label.end - label.start + 1;
            infoRange.textContent = `Range: ${startHex} - ${endHex} (${length} byte${length !== 1 ? "s" : ""})`;

            const baseOffset = Number(cachedMeta?.start_offset) || 0;
            const fileStart = baseOffset + label.start;
            const fileEnd = baseOffset + label.end;
            const fileStartHex = `0x${fileStart.toString(16).padStart(8, "0")}`;
            const fileEndHex = `0x${fileEnd.toString(16).padStart(8, "0")}`;
            infoAddress.textContent = `Address: ${fileStartHex} - ${fileEndHex}`;
            infoAddress.style.display = "block";
        }
    };

    // Event delegation: one listener on hexRows
    hexRows.addEventListener("click", (e) => {
        const cell = e.target.closest(".hex-cell, .text-cell");
        if (cell && cell.dataset.labelKey) {
            showInfoBox(cell.dataset.labelKey);
            // Clear previous selection
            hexRows.querySelectorAll(".selected").forEach((el) => el.classList.remove("selected"));
            // Highlight all cells sharing this label key
            hexRows.querySelectorAll(`[data-label-key="${cell.dataset.labelKey}"]`).forEach((el) => el.classList.add("selected"));
        }
    });

    const encodeDb = encodeURIComponent(dbName);

    const fetchJson = async (url) => {
        const response = await fetch(url);
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || "Request failed");
        }
        return data;
    };

    // Build a collapsed row marker (hexdump-style *)
    const buildCollapsedRowElement = (row) => {
        const rowEl = document.createElement("div");
        rowEl.className = "hex-row hex-row-collapsed";

        const markerEl = document.createElement("span");
        markerEl.className = "hex-collapsed-marker";
        markerEl.textContent = "*";
        markerEl.title = `${row.collapsed_count} identical row${row.collapsed_count > 1 ? "s" : ""} omitted`;

        rowEl.appendChild(markerEl);
        return rowEl;
    };

    // Build a single row element
    const buildRowElement = (row, groupSize) => {
        // Handle collapsed rows
        if (row.collapsed) {
            return buildCollapsedRowElement(row);
        }

        const rowEl = document.createElement("div");
        rowEl.className = "hex-row";

        const offsetEl = document.createElement("span");
        offsetEl.className = "hex-offset";
        let offsetText = "";
        if (addressMode === "local-hex") {
            offsetText = row.local_offset_hex;
        } else if (addressMode === "local-dec") {
            offsetText = row.local_offset_dec;
        } else if (addressMode === "file-hex") {
            offsetText = row.file_offset_hex;
        } else if (addressMode === "file-dec") {
            offsetText = row.file_offset_dec;
        }
        offsetEl.textContent = offsetText;

        // Build hex cells
        const hexParts = [];
        const labels = row.labels || [];
        row.hex_cells.forEach((cell, index) => {
            const label = labels[index];
            const classes = ["hex-cell"];
            let dataAttrs = "";

            if (label) {
                const targets = label.targets || ["hex", "text"];
                if (targets.includes("hex") && label.classes) {
                    classes.push(...label.classes);
                }
                if (label.title && label.start !== null) {
                    const labelKey = `${label.start}-${label.end}`;
                    labelMap[labelKey] = label;
                    dataAttrs = ` data-label-key="${labelKey}"`;
                }
                if (label.is_border_first) classes.push("range-start");
                if (label.is_border_last) classes.push("range-end");
            }

            hexParts.push(`<span class="${classes.join(" ")}"${dataAttrs}>${cell}</span>`);

            if (groupSize > 0 && (index + 1) % groupSize === 0 && index < row.hex_cells.length - 1) {
                hexParts.push("  ");
            } else if (index < row.hex_cells.length - 1) {
                hexParts.push(" ");
            }
        });

        const hexEl = document.createElement("span");
        hexEl.className = "hex-bytes";
        hexEl.innerHTML = hexParts.join("");

        // Build text cells
        const textParts = [];
        if (row.text_cells) {
            row.text_cells.forEach((cell, index) => {
                const label = labels[index];
                const classes = ["text-cell"];
                let dataAttrs = "";

                if (label) {
                    const targets = label.targets || ["hex", "text"];
                    if (targets.includes("text") && label.classes) {
                        classes.push(...label.classes);
                    }
                    if (label.title && label.start !== null) {
                        const labelKey = `${label.start}-${label.end}`;
                        labelMap[labelKey] = label;
                        dataAttrs = ` data-label-key="${labelKey}"`;
                    }
                }

                textParts.push(`<span class="${classes.join(" ")}"${dataAttrs}>${cell}</span>`);
            });
        }

        const textEl = document.createElement("span");
        textEl.className = "hex-text";
        textEl.innerHTML = textParts.join("");

        const gap1 = document.createElement("span");
        gap1.className = "hex-gap";
        const gap2 = document.createElement("span");
        gap2.className = "hex-gap";

        rowEl.appendChild(offsetEl);
        rowEl.appendChild(gap1);
        rowEl.appendChild(hexEl);
        rowEl.appendChild(gap2);
        rowEl.appendChild(textEl);

        return rowEl;
    };

    // Calculate visible row range
    const getVisibleRange = () => {
        const scrollTop = hexRows.scrollTop;
        const viewportHeight = hexRows.clientHeight;

        const startRow = Math.max(0, Math.floor(scrollTop / ROW_HEIGHT) - BUFFER_ROWS);
        const endRow = Math.min(
            cachedRows.length,
            Math.ceil((scrollTop + viewportHeight) / ROW_HEIGHT) + BUFFER_ROWS
        );

        return { start: startRow, end: endRow };
    };

    // Render only visible rows
    const renderVisibleRows = () => {
        if (!cachedRows.length || !innerContainer) return;

        const { start, end } = getVisibleRange();

        // Skip if range hasn't changed significantly
        if (start === lastRenderedRange.start && end === lastRenderedRange.end) {
            return;
        }
        lastRenderedRange = { start, end };

        const groupSize = Number(cachedMeta?.group_size) || 8;
        const fragment = document.createDocumentFragment();

        for (let i = start; i < end; i++) {
            const row = cachedRows[i];
            if (!row) continue;

            const rowEl = buildRowElement(row, groupSize);
            rowEl.style.position = "absolute";
            rowEl.style.top = `${i * ROW_HEIGHT}px`;
            rowEl.style.left = "0";
            rowEl.style.right = "0";
            fragment.appendChild(rowEl);
        }

        innerContainer.innerHTML = "";
        innerContainer.appendChild(fragment);
    };

    // Throttle scroll handler
    let scrollTimeout = null;
    const handleScroll = () => {
        if (scrollTimeout) return;
        scrollTimeout = setTimeout(() => {
            scrollTimeout = null;
            renderVisibleRows();
        }, 16); // ~60fps
    };

    const renderHex = (rows, meta) => {
        hexRows.innerHTML = "";
        labelMap = {};
        currentLabelKey = null;
        lastRenderedRange = { start: -1, end: -1 };

        if (!rows || !rows.length) {
            hexRows.textContent = "(empty)";
            innerContainer = null;
        } else {
            // Create inner container with full height
            innerContainer = document.createElement("div");
            innerContainer.className = "hex-rows-inner";
            innerContainer.style.height = `${rows.length * ROW_HEIGHT}px`;
            hexRows.appendChild(innerContainer);

            // Initial render of visible rows
            renderVisibleRows();
        }

        if (meta) {
            const parts = [];
            if (meta.encoding) parts.push(`Encoding: ${meta.encoding}`);
            if (meta.page_size) parts.push(`Page size: ${meta.page_size}`);
            if (meta.page_count) parts.push(`Pages: ${meta.page_count}`);
            if (meta.frame_count) parts.push(`Frames: ${meta.frame_count}`);
            if (meta.page_number) parts.push(`Frame page: ${meta.page_number}`);
            metaBox.textContent = parts.join(" | ");
        } else {
            metaBox.textContent = "";
        }
    };

    const updateUnitControls = (meta) => {
        currentUnitMeta = meta || {};

        if (unitWindowPrev) {
            unitWindowPrev.disabled = !meta || !meta.has_prev_window;
        }
        if (unitWindowNext) {
            unitWindowNext.disabled = !meta || !meta.has_next_window;
        }
        if (unitWindowLabel) {
            if (meta && meta.unit_window_start !== null && meta.unit_window_end !== null) {
                unitWindowLabel.textContent = `${meta.unit_window_start}-${meta.unit_window_end} / ${meta.unit_total}`;
            } else {
                unitWindowLabel.textContent = "";
            }
        }
        if (unitJumpInput) {
            if (meta && meta.unit_min !== null && meta.unit_max !== null) {
                unitJumpInput.min = String(meta.unit_min);
                unitJumpInput.max = String(meta.unit_max);
                unitJumpInput.placeholder = `${meta.unit_min}-${meta.unit_max}`;
            } else {
                unitJumpInput.removeAttribute("min");
                unitJumpInput.removeAttribute("max");
                unitJumpInput.placeholder = "";
            }
        }
    };

    // Add scroll listener
    hexRows.addEventListener("scroll", handleScroll);

    const loadUnits = async ({ offset = 0, preferredUnit = null, autoLoad = true } = {}) => {
        const fileKey = fileSelect.value;
        unitSelect.innerHTML = "";
        hexRows.textContent = "Loading...";
        try {
            const data = await fetchJson(
                `/api/${encodeDb}/units?file=${encodeURIComponent(fileKey)}&offset=${encodeURIComponent(offset)}&limit=${UNIT_WINDOW_LIMIT}`
            );
            const units = data.units || [];
            const meta = data.meta || {};
            unitWindowOffset = Number(meta.unit_offset) || 0;
            updateUnitControls(meta);

            units.forEach((unit) => {
                const option = document.createElement("option");
                option.value = unit;
                option.textContent = unit;
                unitSelect.appendChild(option);
            });

            if (units.length) {
                let selected = units[0];
                if (preferredUnit !== null && preferredUnit !== undefined) {
                    const target = Number(preferredUnit);
                    if (units.includes(target)) {
                        selected = target;
                    }
                }
                unitSelect.value = String(selected);
                if (autoLoad) {
                    await loadUnit(selected);
                }
            } else {
                hexRows.textContent = "(no units)";
            }
        } catch (error) {
            updateUnitControls(null);
            hexRows.textContent = error.message;
        }
    };

    const loadUnit = async (explicitUnit = null) => {
        const fileKey = fileSelect.value;
        const unit = explicitUnit !== null ? explicitUnit : unitSelect.value;
        if (unit === "" || unit === null || unit === undefined) {
            return;
        }
        hexRows.textContent = "Loading...";
        try {
            const data = await fetchJson(
                `/api/${encodeDb}/read?file=${encodeURIComponent(fileKey)}&unit=${encodeURIComponent(unit)}`
            );
            cachedRows = data.rows || [];
            cachedMeta = data.meta || {};
            renderHex(cachedRows, cachedMeta);
        } catch (error) {
            hexRows.textContent = error.message;
        }
    };

    const jumpToUnit = async () => {
        if (!unitJumpInput) {
            return;
        }
        const raw = unitJumpInput.value.trim();
        if (!raw) {
            return;
        }
        const target = Number.parseInt(raw, 10);
        if (Number.isNaN(target)) {
            hexRows.textContent = "Unit must be an integer";
            return;
        }

        const min = currentUnitMeta.unit_min;
        const max = currentUnitMeta.unit_max;
        if (min === null || min === undefined || max === null || max === undefined) {
            return;
        }
        if (target < min || target > max) {
            hexRows.textContent = `Unit out of range (${min}-${max})`;
            return;
        }

        const offset = Math.floor((target - min) / UNIT_WINDOW_LIMIT) * UNIT_WINDOW_LIMIT;
        await loadUnits({ offset, preferredUnit: target, autoLoad: false });
        unitSelect.value = String(target);
        await loadUnit(target);
    };

    const loadFiles = async () => {
        try {
            const data = await fetchJson(`/api/${encodeDb}/files`);
            data.files.forEach((item) => {
                const option = document.createElement("option");
                option.value = item.key;
                option.textContent = item.key;
                fileSelect.appendChild(option);
            });
            if (data.files.length) {
                fileSelect.value = data.files[0].key;
                unitWindowOffset = 0;
                updateUnitControls(null);
                await loadUnits({ offset: unitWindowOffset });
            }
        } catch (error) {
            hexRows.textContent = error.message;
        }
    };

    fileSelect.addEventListener("change", async () => {
        unitWindowOffset = 0;
        await loadUnits({ offset: unitWindowOffset });
    });
    unitSelect.addEventListener("change", () => loadUnit());
    if (unitWindowPrev) {
        unitWindowPrev.addEventListener("click", async () => {
            const nextOffset = Math.max(unitWindowOffset - UNIT_WINDOW_LIMIT, 0);
            await loadUnits({ offset: nextOffset, preferredUnit: Number(unitSelect.value) });
        });
    }
    if (unitWindowNext) {
        unitWindowNext.addEventListener("click", async () => {
            const nextOffset = unitWindowOffset + UNIT_WINDOW_LIMIT;
            await loadUnits({ offset: nextOffset, preferredUnit: Number(unitSelect.value) });
        });
    }
    if (unitJumpGo) {
        unitJumpGo.addEventListener("click", jumpToUnit);
    }
    if (unitJumpInput) {
        unitJumpInput.addEventListener("keydown", (event) => {
            if (event.key === "Enter") {
                event.preventDefault();
                jumpToUnit();
            }
        });
    }
    if (addressToggle) {
        addressToggle.addEventListener("click", (event) => {
            const button = event.target.closest(".toggle-button");
            if (!button) return;
            addressMode = button.dataset.mode;
            document.querySelectorAll(".toggle-button").forEach((btn) => {
                btn.classList.toggle("active", btn === button);
            });
            renderHex(cachedRows, cachedMeta);
        });
        const defaultButton = addressToggle.querySelector('[data-mode="local-hex"]');
        if (defaultButton) {
            defaultButton.classList.add("active");
        }
    }

    loadFiles();
})();
