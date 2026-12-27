/* =========================================================
   FOODREDISTRIBUTE
   FRONTEND JAVASCRIPT
   Flask API + JWT Authentication
   ========================================================= */


/* =========================================================
   CONFIGURATION
   ========================================================= */

const isLocalFrontend =
    ["localhost", "127.0.0.1"].includes(window.location.hostname) &&
    window.location.port !== "5000";
const API_BASE = window.FOODHUB_API_BASE ||
    (isLocalFrontend ? "http://127.0.0.1:5000/api" : "/api");


/* =========================================================
   LOCAL STORAGE HELPERS
   ========================================================= */

function getToken() {
    return localStorage.getItem("access_token") ||
        sessionStorage.getItem("access_token");
}

function getLoggedInUser() {
    const user = localStorage.getItem("loggedInUser") ||
        sessionStorage.getItem("loggedInUser");

    if (!user) {
        return null;
    }

    try {
        return JSON.parse(user);
    } catch (error) {
        return null;
    }
}


function saveLoggedInUser(user) {
    const storage = localStorage.getItem("access_token")
        ? localStorage
        : sessionStorage;
    storage.setItem(
        "loggedInUser",
        JSON.stringify(user)
    );
}

/* =========================================================
   LOAD DONOR REWARD POINTS
   ========================================================= */

async function loadDonorRewardPoints() {

    const rewardElement =
        document.getElementById(
            "rewardPointsValue"
        );

    if (
        !rewardElement ||
        !getToken() ||
        normalizeRole(getLoggedInUser()?.role) !== "donor"
    ) {
        return;
    }

    rewardElement.textContent = "Loading…";
    try {
        const result = await apiRequest("/auth/me");
        if (!result || !result.success) {
            rewardElement.textContent =
                result?.error || "Unavailable";
            return;
        }

        const user = result.user || result.data;
        if (!user || !Number.isFinite(Number(user.reward_points))) {
            rewardElement.textContent = "Unavailable";
            return;
        }

        rewardElement.textContent = user.reward_points;
    } catch (error) {
        console.error("Donor reward points error:", error);
        rewardElement.textContent = "Unavailable";
    }
}

function clearSession() {
    localStorage.removeItem("access_token");
    localStorage.removeItem("loggedInUser");
    sessionStorage.removeItem("access_token");
    sessionStorage.removeItem("loggedInUser");
}


function logoutUser() {

    const token = getToken();

    /*
     * Tell backend about logout if possible.
     * Even if this fails, local session is cleared.
     */
    if (token) {
        fetch(API_BASE + "/auth/logout", {
            method: "POST",
            headers: {
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json"
            }
        }).catch(function () {
            // Ignore logout API errors.
        });
    }

    clearSession();

    window.location.href = "login.html";
}


/* =========================================================
   GENERAL API REQUEST FUNCTION
   ========================================================= */

async function apiRequest(endpoint, options = {}) {

    const token = getToken();

    const headers = {
        "Content-Type": "application/json",
        ...(options.headers || {})
    };

    if (token) {
        headers["Authorization"] =
            "Bearer " + token;
    }

    try {

        const response = await fetch(
            API_BASE + endpoint,
            {
                ...options,
                headers: headers
            }
        );

        let data = {};

        try {
            data = await response.json();
        } catch (error) {
            data = {};
        }


        /* =================================================
           IMPORTANT 401 FIX
           =================================================

           A 401 during LOGIN means wrong credentials.

           It does NOT mean that the user's existing
           session expired.

           Therefore we must NOT show the
           "session expired" popup for login.
        */

        if (response.status === 401) {

            if (endpoint === "/auth/login") {

                return {
                    ...data,
                    success: false,
                    status: 401
                };
            }


            /*
             * For protected pages, 401 really means
             * the token is invalid or expired.
             */

            clearSession();

            alert(
                "Your session has expired. Please login again."
            );

            window.location.href = "login.html";

            return null;
        }


        return {
            ...data,
            success:
                data.success !== undefined
                    ? data.success
                    : response.ok,
            error:
                data.error ||
                (!response.ok ? data.message : undefined),
            status: response.status,
            ok: response.ok
        };

    } catch (error) {

        console.error(
            "API request error:",
            error
        );

        throw error;
    }
}


function showTableMessage(tableBodyId, columnCount, message) {
    const tableBody = document.getElementById(tableBodyId);
    if (!tableBody) {
        return;
    }

    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = columnCount;
    cell.textContent = message;
    row.appendChild(cell);
    tableBody.replaceChildren(row);
}

function setButtonPending(button, label) {
    if (!button) {
        return function () {};
    }

    const originalHTML = button.innerHTML;
    const wasDisabled = button.disabled;
    button.disabled = true;
    button.textContent = label;

    return function () {
        button.innerHTML = originalHTML;
        button.disabled = wasDisabled;
    };
}


/* =========================================================
   LOGIN PROTECTION
   ========================================================= */

function requireLogin() {

    const token = getToken();
    const user = getLoggedInUser();

    if (!token || !user) {

        alert("Please login first.");

        window.location.href =
            "login.html";

        return false;
    }

    return true;
}

function requireRole(requiredRole) {
    if (!requireLogin()) {
        return false;
    }

    const user = getLoggedInUser();
    if (normalizeRole(user?.role) === requiredRole) {
        return true;
    }

    alert(`This page is available to ${requiredRole} accounts.`);
    redirectUser(user);
    return false;
}


/* =========================================================
   HTML ESCAPE
   ========================================================= */

function escapeHTML(value) {

    if (value === null ||
        value === undefined) {
        return "";
    }

    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

/* =========================================================
   FORMAT DATE
   ========================================================= */

function formatDate(value) {

    if (!value) {
        return "-";
    }

    try {

        return new Date(value)
            .toLocaleString();

    } catch (error) {

        return value;
    }
}


/* =========================================================
   NORMALIZE ROLE
   ========================================================= */

function normalizeRole(role) {

    const normalized = String(role || "")
        .trim()
        .toLowerCase();

    if (normalized === "individual") {
        return "donor";
    }

    return normalized;
}


function formatConfidence(value) {
    if (value === null || value === undefined || value === "") {
        return "-";
    }

    const numeric = Number(value);

    if (Number.isNaN(numeric)) {
        return "-";
    }

    if (numeric <= 1) {
        return `${(numeric * 100).toFixed(1)}%`;
    }

    return `${Math.min(numeric, 100).toFixed(1)}%`;
}


function getPriorityBadgeClass(priority) {
    const value = String(priority || "").trim();

    if (value.toLowerCase() === "critical") {
        return "priority-critical";
    }

    if (value.toLowerCase() === "high") {
        return "priority-high";
    }
    if (value.toLowerCase() === "medium") {
        return "priority-medium";
    }
    if (value.toLowerCase() === "low") {
        return "neutral";
    }

    return "priority-low";
}

function getStatusClass(status) {
    return ["DELIVERED", "COMPLETED"].includes(
        String(status || "").trim().toUpperCase()
    ) ? "delivered" : "pending";
}

function setPriorityBadge(priority) {
    const value = String(priority || "").trim();
    const element = document.getElementById("foodPriorityValue");

    if (!element) {
        return;
    }

    element.className = "priority-value";
    element.classList.add(getPriorityBadgeClass(value));
    element.textContent = value || "-";
}


/* =========================================================
   REDIRECT USER
   ========================================================= */

function redirectUser(user) {

    const role =
        normalizeRole(user.role);

    if (role === "ngo") {

        window.location.href =
            "ngo_dashboard.html";

    } else if (role === "admin") {

        window.location.href =
            "admin.html";

    } else if (role === "volunteer") {

        window.location.href =
            "volunteer.html";

    } else {

        window.location.href =
            "dashboard.html";
    }
}


/* =========================================================
   REGISTER
   ========================================================= */

const registerForm =
    document.getElementById("registerForm");


if (registerForm) {
    const registerRoleElement =
        document.getElementById("accountType");
    const adminBootstrapField =
        document.getElementById("adminBootstrapField");
    const adminBootstrapKeyElement =
        document.getElementById("adminBootstrapKey");

    function updateAdminBootstrapField() {
        const isAdmin =
            registerRoleElement &&
            normalizeRole(registerRoleElement.value) === "admin";

        if (adminBootstrapField) {
            adminBootstrapField.hidden = !isAdmin;
        }
        if (adminBootstrapKeyElement) {
            adminBootstrapKeyElement.required = Boolean(isAdmin);
            if (!isAdmin) {
                adminBootstrapKeyElement.value = "";
            }
        }
    }

    if (registerRoleElement) {
        registerRoleElement.addEventListener(
            "change",
            updateAdminBootstrapField
        );
        updateAdminBootstrapField();
    }

    registerForm.addEventListener(
        "submit",
        async function (event) {

            event.preventDefault();

            const nameElement =
                document.getElementById("fullName");

            const emailElement =
                document.getElementById("registerEmail");

            const phoneElement =
                document.getElementById("registerPhone");

            const roleElement =
                document.getElementById("accountType");

            const passwordElement =
                document.getElementById(
                    "registerPassword"
                );

            const confirmPasswordElement =
                document.getElementById(
                    "confirmPassword"
                );

            const addressElement =
                document.getElementById(
                    "registerAddress"
                );

            const cityElement =
                document.getElementById(
                    "registerCity"
                );

            const pincodeElement =
                document.getElementById(
                    "registerPincode"
                );

            const message =
                document.getElementById(
                    "registerMessage"
                );


            const name =
                nameElement
                    ? nameElement.value.trim()
                    : "";

            const email =
                emailElement
                    ? emailElement.value.trim()
                    : "";

            const phone =
                phoneElement
                    ? phoneElement.value.trim()
                    : "";

            const role =
                roleElement
                    ? roleElement.value
                    : "";

            const adminBootstrapKey =
                adminBootstrapKeyElement
                    ? adminBootstrapKeyElement.value
                    : "";

            const password =
                passwordElement
                    ? passwordElement.value
                    : "";

            const confirmPassword =
                confirmPasswordElement
                    ? confirmPasswordElement.value
                    : "";

            const address =
                addressElement
                    ? addressElement.value.trim()
                    : "";

            const city =
                cityElement
                    ? cityElement.value.trim()
                    : "";

            const pincode =
                pincodeElement
                    ? pincodeElement.value.trim()
                    : "";


            /* Validation */

            if (!name) {

                message.textContent =
                    "❌ Please enter your name.";

                message.style.color =
                    "#d32f2f";

                return;
            }


            if (!email) {

                message.textContent =
                    "❌ Please enter your email.";

                message.style.color =
                    "#d32f2f";

                return;
            }


            if (!role) {

                message.textContent =
                    "❌ Please select an account type.";

                message.style.color =
                    "#d32f2f";

                return;
            }

            if (!password) {

                message.textContent =
                    "❌ Please enter a password.";

                message.style.color =
                    "#d32f2f";

                return;
            }


            if (password.length < 6) {

                message.textContent =
                    "❌ Password must contain at least 6 characters.";

                message.style.color =
                    "#d32f2f";

                return;
            }


            if (password !== confirmPassword) {

                message.textContent =
                    "❌ Passwords do not match.";

                message.style.color =
                    "#d32f2f";

                return;
            }


            message.textContent =
                "⏳ Creating account...";

            message.style.color =
                "#2e7d32";
            const submitButton =
                registerForm.querySelector('button[type="submit"]');
            if (submitButton) {
                submitButton.disabled = true;
            }


            try {

                /*
                 * Send registration to Flask.
                 */

                const result =
                    await apiRequest(
                        "/auth/register",
                        {
                            method: "POST",

                            body: JSON.stringify({
                                name: name,
                                email: email,
                                password: password,
                                role: normalizeRole(role),
                                admin_bootstrap_key:
                                    normalizeRole(role) === "admin"
                                        ? adminBootstrapKey
                                        : "",
                                phone: phone,
                                address: address,
                                city: city,
                                pincode: pincode
                            })
                        }
                    );

                if (!result) {
                    return;
                }


                if (
                    !result.ok &&
                    !result.success
                ) {

                    const errorMessage =
                        result.error ||
                        result.message ||
                        result.detail ||
                        "Registration failed.";

                    message.textContent =
                        "❌ " + errorMessage;

                    message.style.color =
                        "#d32f2f";

                    return;
                }


                message.textContent =
                    "✅ Account created successfully! Redirecting to login...";

                message.style.color =
                    "#2e7d32";


                registerForm.reset();
                updateAdminBootstrapField();


                setTimeout(
                    function () {

                        window.location.href =
                            "login.html";

                    },
                    1200
                );


            } catch (error) {

                console.error(
                    "Registration error:",
                    error
                );

                message.textContent =
                    "❌ Cannot connect to backend. Make sure Flask is running.";

                message.style.color =
                    "#d32f2f";
            } finally {
                if (submitButton) {
                    submitButton.disabled = false;
                }
            }
        }
    );
}


/* =========================================================
   LOGIN
   ========================================================= */

const loginForm =
    document.getElementById("loginForm");


if (loginForm) {

    const roleElement =
        document.getElementById("userRole");

    if (roleElement) {
        const requestedRole =
            new URLSearchParams(window.location.search).get("role");

        if (
            requestedRole &&
            normalizeRole(requestedRole) === "admin"
        ) {
            roleElement.value = "admin";
        }
    }

    loginForm.addEventListener(
        "submit",
        async function (event) {

            event.preventDefault();


            const roleElement =
                document.getElementById(
                    "userRole"
                );

            const emailElement =
                document.getElementById(
                    "loginEmail"
                );

            const passwordElement =
                document.getElementById(
                    "loginPassword"
                );

            const message =
                document.getElementById(
                    "loginMessage"
                );


            const role =
                roleElement
                    ? normalizeRole(
                        roleElement.value
                    )
                    : "";

            const email =
                emailElement
                    ? emailElement.value.trim()
                    : "";

            const password =
                passwordElement
                    ? passwordElement.value
                    : "";


            if (!email) {

                message.textContent =
                    "❌ Please enter your email.";

                message.style.color =
                    "#d32f2f";

                return;
            }

            if (!password) {

                message.textContent =
                    "❌ Please enter your password.";

                message.style.color =
                    "#d32f2f";

                return;
            }


            message.textContent =
                "⏳ Logging in...";

            message.style.color =
                "#2e7d32";
            const submitButton =
                loginForm.querySelector('button[type="submit"]');
            if (submitButton) {
                submitButton.disabled = true;
            }


            /*
             * Remove old token before attempting
             * a completely new login.
             */

            clearSession();


            try {

                const result =
                    await apiRequest(
                        "/auth/login",
                        {
                            method: "POST",

                            body: JSON.stringify({
                                email: email,
                                password: password
                            })
                        }
                    );


                console.log(
                    "Login response:",
                    result
                );


                if (!result) {
                    return;
                }


                /*
                 * IMPORTANT:
                 *
                 * Do not use:
                 *
                 * if (result.status === 401)
                 *
                 * to show "session expired".
                 *
                 * Login 401 means incorrect credentials.
                 */


                if (
                    result.status === 401 ||
                    result.success === false ||
                    result.ok === false
                ) {

                    const errorMessage =
                        result.error ||
                        result.message ||
                        result.detail ||
                        "Invalid email or password.";

                    message.textContent =
                        "❌ " + errorMessage;

                    message.style.color =
                        "#d32f2f";

                    return;
                }


                /*
                 * Backend normally returns:
                 *
                 * access_token
                 * user
                 *
                 * Handle both normal and nested
                 * response formats.
                 */

                const token =
                    result.access_token ||
                    result.token;


                let user =
                    result.user ||
                    result.data ||
                    null;


                /*
                 * If backend returns user fields
                 * directly, create the user object.
                 */

                if (!user && result.user_id) {

                    user = {
                        id: result.user_id,
                        name: result.name,
                        email: email,
                        role: result.role,
                        location: result.location
                    };
                }


                if (!token) {

                    message.textContent =
                        "❌ Login response did not contain an access token.";

                    message.style.color =
                        "#d32f2f";

                    console.error(
                        "Missing access token:",
                        result
                    );

                    return;
                }


                if (!user) {

                    message.textContent =
                        "❌ Login response did not contain user information.";

                    message.style.color =
                        "#d32f2f";

                    console.error(
                        "Missing user:",
                        result
                    );

                    return;
                }


                /*
                 * Check selected role.
                 */

                const backendRole =
                    normalizeRole(user.role);


                if (
                    role &&
                    role !== backendRole
                ) {

                    message.textContent =
                        "ℹ️ Selected role does not match the account. Logging in with the account role instead...";

                    message.style.color =
                        "#2e7d32";
                }


                /*
                 * Save login session.
                 */

                const rememberMe =
                    document.getElementById("rememberMe")?.checked || false;
                const storage = rememberMe ? localStorage : sessionStorage;
                storage.setItem(
                    "access_token",
                    token
                );

                saveLoggedInUser(user);


                message.textContent =
                    "✅ Login successful! Redirecting...";

                message.style.color =
                    "#2e7d32";


                setTimeout(
                    function () {

                        redirectUser(user);

                    },
                    700
                );


            } catch (error) {

                console.error(
                    "Login error:",
                    error
                );

                message.textContent =
                    "❌ Cannot connect to backend. Make sure Flask is running.";

                message.style.color =
                    "#d32f2f";
            } finally {
                if (submitButton) {
                    submitButton.disabled = false;
                }
            }
        }
    );
}

const togglePasswordButton =
    document.getElementById("togglePassword");
if (togglePasswordButton) {
    togglePasswordButton.addEventListener("click", function () {
        const passwordInput = document.getElementById("loginPassword");
        if (!passwordInput) {
            return;
        }

        const isVisible = passwordInput.type === "text";
        passwordInput.type = isVisible ? "password" : "text";
        togglePasswordButton.setAttribute(
            "aria-label",
            isVisible ? "Show password" : "Hide password"
        );
    });
}


/* =========================================================
   FOOD PRIORITY PREDICTION
   ========================================================= */

const foodPriorityForm = document.getElementById("foodPriorityForm");

if (foodPriorityForm) {
    foodPriorityForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        const expiryHoursElement = document.getElementById("expiryHours");
        const quantityElement = document.getElementById("quantity");
        const foodTypeElement = document.getElementById("foodType");
        const donationAgeHoursElement = document.getElementById("donationAgeHours");
        const storageConditionElement = document.getElementById("storageCondition");
        const foodCategoryElement = document.getElementById("foodCategory");
        const errorElement = document.getElementById("foodPriorityError");
        const resultElement = document.getElementById("foodPriorityResult");
        const priorityElement = document.getElementById("foodPriorityValue");
        const confidenceElement = document.getElementById("foodPriorityConfidence");
        const messageElement = document.getElementById("foodPriorityMessage");

        if (errorElement) {
            errorElement.textContent = "";
            errorElement.style.display = "none";
        }

        if (resultElement) {
            resultElement.classList.add("hidden");
        }

        const payload = {
            expiry_hours: expiryHoursElement ? Number(expiryHoursElement.value) : NaN,
            quantity: quantityElement ? Number(quantityElement.value) : NaN,
            food_type: foodTypeElement ? foodTypeElement.value.trim() : "",
            donation_age_hours: donationAgeHoursElement ? Number(donationAgeHoursElement.value) : NaN,
            storage_condition: storageConditionElement ? storageConditionElement.value.trim() : "",
            food_category: foodCategoryElement ? foodCategoryElement.value.trim() : ""
        };

        if (
            !Number.isFinite(payload.expiry_hours) ||
            payload.expiry_hours < 0 ||
            !Number.isFinite(payload.quantity) ||
            payload.quantity <= 0 ||
            !Number.isFinite(payload.donation_age_hours) ||
            payload.donation_age_hours < 0 ||
            !payload.food_type ||
            !payload.storage_condition ||
            !payload.food_category
        ) {
            if (errorElement) {
                errorElement.textContent = "Please enter valid values for all six fields before predicting.";
                errorElement.style.display = "block";
            }
            return;
        }

        const submitButton =
            foodPriorityForm.querySelector('button[type="submit"]');
        const restoreButton =
            setButtonPending(submitButton, "Predicting…");

        try {
            const response = await fetch(`${API_BASE}/food-priority/predict`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(payload)
            });

            const data = await response.json().catch(() => ({}));

            if (!response.ok || !data || data.success !== true) {
                const errorText = data && (data.error || data.message) ? (data.error || data.message) : "Prediction failed. Please check your values and try again.";

                if (errorElement) {
                    errorElement.textContent = errorText;
                    errorElement.style.display = "block";
                }

                if (resultElement) {
                    resultElement.classList.add("hidden");
                }
                return;
            }

            const predictedPriority = data.priority || "-";
            const confidenceValue = data.confidence;

            if (priorityElement) {
                priorityElement.textContent = predictedPriority;
                setPriorityBadge(predictedPriority);
            }

            if (confidenceElement) {
                confidenceElement.textContent = formatConfidence(confidenceValue);
            }

            if (messageElement) {
                messageElement.textContent = `Food priority is assessed as ${predictedPriority}.`;
            }

            if (resultElement) {
                resultElement.classList.remove("hidden");
            }

        } catch (error) {
            console.error("Food priority prediction error:", error);

            if (errorElement) {
                errorElement.textContent = "Unable to contact the prediction API. Please make sure the Flask backend is running on port 5000.";
                errorElement.style.display = "block";
            }
        } finally {
            restoreButton();
        }
    });
}


/* =========================================================
   FOOD PRIORITY PREDICTION
   ========================================================= */

const predictPriorityButton = document.getElementById("predictPriorityButton");

function getPriorityAnalysisContext() {
    const foodExpiryInput = document.getElementById("foodExpiry");
    const foodQuantityInput = document.getElementById("foodQuantity");
    const foodTypeSelect = document.getElementById("foodType");
    const storageConditionInput = document.getElementById("priorityStorageCondition");
    const foodCategoryInput = document.getElementById("priorityFoodCategory");

    const expiryDate = foodExpiryInput && foodExpiryInput.value ? new Date(foodExpiryInput.value) : null;
    const expiryHours = expiryDate && !Number.isNaN(expiryDate.getTime())
        ? Math.max(0, (expiryDate.getTime() - Date.now()) / (1000 * 60 * 60))
        : 0;

    const quantityValue = Number((foodQuantityInput?.value || "0").toString().replace(/[^0-9.\-]/g, ""));
    const foodType = (foodTypeSelect?.value || "").trim();
    const storageCondition = storageConditionInput?.value || "refrigerated";
    const foodCategory = foodCategoryInput?.value || "non_vegetarian";
    const donationAgeHours = Math.max(0, Math.min(72, expiryHours > 0 ? Math.max(1, Math.round(Math.max(0, 24 - expiryHours))) : 1));

    return {
        expiryDate,
        expiryHours,
        quantityValue,
        foodType,
        storageCondition,
        foodCategory,
        donationAgeHours
    };
}

function setPriorityStatusUI(priority, confidence, probabilities = {}) {
    const valueElement = document.getElementById("priorityResultValue");
    const confidenceElement = document.getElementById("priorityResultConfidence");
    const detailsElement = document.getElementById("priorityResultDetails");

    if (valueElement) {
        valueElement.textContent = priority || "-";
        valueElement.className = "priority-badge neutral";

        if (priority === "Critical") valueElement.classList.add("priority-critical");
        else if (priority === "High") valueElement.classList.add("priority-high");
        else if (priority === "Medium") valueElement.classList.add("priority-medium");
        else if (priority === "Low") valueElement.classList.add("priority-low");
    }

    if (confidenceElement) {
        const numericConfidence = Number(confidence);
        confidenceElement.textContent = Number.isFinite(numericConfidence)
            ? (numericConfidence <= 1 ? `${(numericConfidence * 100).toFixed(1)}%` : `${numericConfidence.toFixed(1)}%`)
            : "-";
    }

    const detailText = {
        Critical: "Immediate redistribution is recommended because this donation is likely to expire or spoil soon.",
        High: "This donation needs early dispatch and attention to prevent food loss and spoilage.",
        Medium: "This donation should be prioritized soon but can be scheduled within the next wave of operations.",
        Low: "This donation has a healthier time window and can be handled as part of a routine redistribution cycle."
    };

    if (detailsElement) {
        detailsElement.textContent = detailText[priority] || "Priority is being evaluated based on donation urgency.";
    }

    ["Critical", "High", "Medium", "Low"].forEach((level) => {
        const element = document.getElementById(`prob${level}`);
        if (element) {
            const value = probabilities && probabilities[level] !== undefined
                ? Number(probabilities[level])
                : NaN;
            element.textContent = Number.isFinite(value)
                ? `${(value * 100).toFixed(1)}%`
                : "Unavailable";
        }
    });
}

if (predictPriorityButton) {
    predictPriorityButton.addEventListener("click", async function () {
        const foodExpiryInput = document.getElementById("foodExpiry");
        const foodQuantityInput = document.getElementById("foodQuantity");
        const foodTypeSelect = document.getElementById("foodType");
        const storageConditionInput = document.getElementById("priorityStorageCondition");
        const foodCategoryInput = document.getElementById("priorityFoodCategory");
        const errorElement = document.getElementById("priorityPredictionError");
        const resultElement = document.getElementById("priorityPredictionResult");

        if (!foodExpiryInput || !foodQuantityInput || !foodTypeSelect) {
            if (errorElement) {
                errorElement.textContent = "Donation form fields are missing. Please refresh the page.";
                errorElement.style.display = "block";
            }
            return;
        }

        if (!foodExpiryInput.value || Number.isNaN(new Date(foodExpiryInput.value).getTime())) {
            const futureDate = new Date(Date.now() + 2 * 60 * 60 * 1000);
            foodExpiryInput.value = futureDate.toISOString().slice(0, 16);
        }

        if (!foodQuantityInput.value || Number.parseFloat(foodQuantityInput.value) <= 0) {
            foodQuantityInput.value = "10";
        }

        if (!foodTypeSelect.value || !["cooked", "bakery", "fruits", "vegetables", "packaged"].includes(foodTypeSelect.value)) {
            foodTypeSelect.value = "cooked";
        }

        if (!storageConditionInput || !storageConditionInput.value) {
            if (storageConditionInput) storageConditionInput.value = "refrigerated";
        }

        if (!foodCategoryInput || !foodCategoryInput.value) {
            if (foodCategoryInput) foodCategoryInput.value = "non_vegetarian";
        }

        const context = getPriorityAnalysisContext();
        const analysisExpiryLabel = document.getElementById("analysisExpiryLabel");
        const analysisQuantityLabel = document.getElementById("analysisQuantityLabel");
        const analysisFoodTypeLabel = document.getElementById("analysisFoodTypeLabel");

        if (analysisExpiryLabel) {
            const expiryText = context.expiryDate ? `${context.expiryHours.toFixed(1)} hrs` : "Not set";
            analysisExpiryLabel.textContent = expiryText;
        }

        if (analysisQuantityLabel) {
            analysisQuantityLabel.textContent = Number.isFinite(context.quantityValue) ? `${context.quantityValue} kg` : "--";
        }

        if (analysisFoodTypeLabel) {
            analysisFoodTypeLabel.textContent = context.foodType || "Unspecified";
        }

        if (errorElement) {
            errorElement.style.display = "none";
            errorElement.textContent = "";
        }

        if (resultElement) {
            resultElement.classList.add("hidden");
        }

        if (
            !Number.isFinite(context.expiryHours) || context.expiryHours < 0 ||
            !Number.isFinite(context.quantityValue) || context.quantityValue <= 0 ||
            !context.foodType ||
            !context.storageCondition ||
            !context.foodCategory
        ) {
            if (errorElement) {
                errorElement.textContent = "Please complete the donation form before running the priority analysis.";
                errorElement.style.display = "block";
            }
            return;
        }

        const payload = {
            expiry_hours: Number(context.expiryHours.toFixed(2)),
            quantity: Number(context.quantityValue),
            food_type: context.foodType,
            donation_age_hours: Number(context.donationAgeHours),
            storage_condition: context.storageCondition,
            food_category: context.foodCategory
        };

        try {
            const response = await fetch(`${API_BASE}/food-priority/predict`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(payload)
            });

            const data = await response.json().catch(() => ({}));

            if (!response.ok || !data || data.success !== true) {
                const message = data && (data.error || data.message) ? (data.error || data.message) : "Prediction failed.";

                if (errorElement) {
                    errorElement.textContent = message;
                    errorElement.style.display = "block";
                }
                return;
            }

            const priority = data.priority || "-";
            const confidence = data.confidence;
            const probabilities = data.probabilities || {};

            setPriorityStatusUI(priority, confidence, probabilities);

            if (resultElement) {
                resultElement.classList.remove("hidden");
            }
        } catch (error) {
            console.error("Food priority prediction error:", error);

            if (errorElement) {
                errorElement.textContent = "Unable to connect to the Flask API. Make sure the backend is running on port 5000.";
                errorElement.style.display = "block";
            }
        }
    });
}


/* =========================================================
   DONATE FOOD
   ========================================================= */

const donateForm =
    document.getElementById(
        "donateForm"
    );


if (donateForm) {

    donateForm.addEventListener(
        "submit",
        async function (event) {

            event.preventDefault();


            if (!requireRole("donor")) {
                return;
            }


            const user =
                getLoggedInUser();


            const foodNameElement =
                document.getElementById(
                    "foodName"
                );

            const foodTypeElement =
                document.getElementById(
                    "foodType"
                );

            const quantityElement =
                document.getElementById(
                    "foodQuantity"
                );

            const locationElement =
                document.getElementById(
                    "foodLocation"
                );

            const expiryElement =
                document.getElementById(
                    "foodExpiry"
                );

            const servingsElement =
                document.getElementById(
                    "servings"
                );

            const priorityDonationAgeHoursElement =
                document.getElementById(
                    "priorityDonationAgeHours"
                );

            const priorityStorageConditionElement =
                document.getElementById(
                    "priorityStorageCondition"
                );

            const priorityFoodCategoryElement =
                document.getElementById(
                    "priorityFoodCategory"
                );


            if (!foodNameElement ||
                !quantityElement ||
                !locationElement ||
                !expiryElement) {

                alert(
                    "Some donation form fields are missing."
                );

                return;
            }


            const foodName =
                foodNameElement.value.trim();

            const foodType =
                foodTypeElement
                    ? foodTypeElement.value.trim()
                    : "";

            const quantity =
                parseFloat(
                    quantityElement.value
                );

            const location =
                locationElement.value.trim();

            const expiry =
                expiryElement.value;

            const servings =
                servingsElement
                    ? parseInt(
                        servingsElement.value
                    ) || null
                    : null;


            if (!foodName) {

                alert(
                    "Please enter food name."
                );

                return;
            }


            if (
                isNaN(quantity) ||
                quantity <= 0
            ) {

                alert(
                    "Please enter a valid quantity."
                );

                return;
            }


            if (!location) {

                alert(
                    "Please enter pickup location."
                );

                return;
            }


            if (!expiry) {

                alert(
                    "Please enter expiry time."
                );

                return;
            }

            try {

                const result =
                    await apiRequest(
                        "/donations",
                        {
                            method: "POST",

                            body: JSON.stringify({
                                food_name:
                                    foodName,

                                food_type:
                                    foodType,

                                quantity:
                                    quantity,

                                unit:
                                    "kg",

                                servings:
                                    servings,

                                pickup_location:
                                    location,

                                expiry_time:
                                    expiry,

                                storage_condition:
                                    priorityStorageConditionElement && priorityStorageConditionElement.value
                                        ? priorityStorageConditionElement.value
                                        : "room_temperature",

                                food_category:
                                    priorityFoodCategoryElement && priorityFoodCategoryElement.value
                                        ? priorityFoodCategoryElement.value
                                        : "unknown",

                                donation_age_hours:
                                    priorityDonationAgeHoursElement && priorityDonationAgeHoursElement.value
                                        ? Number(priorityDonationAgeHoursElement.value)
                                        : 0
                            })
                        }
                    );


                if (!result) {
                    return;
                }


                if (
                    !result.ok &&
                    !result.success
                ) {

                    alert(
                        "❌ " +
                        (
                            result.error ||
                            result.message ||
                            result.detail ||
                            "Donation failed."
                        )
                    );

                    return;
                }


                alert(
                    "✅ Food donation submitted successfully!"
                );


                donateForm.reset();


                window.location.href =
                    "dashboard.html";


            } catch (error) {

                console.error(
                    "Donation error:",
                    error
                );

                alert(
                    "❌ Could not submit donation. Check that Flask is running."
                );
            }
        }
    );
}


/* =========================================================
   DONOR DASHBOARD
   ========================================================= */

function addOpenStreetMapLayer(map, onTileError) {
    const layer = L.tileLayer(
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        {
            maxZoom: 19,
            attribution:
                '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>'
        }
    );
    if (onTileError) {
        layer.on("tileerror", onTileError);
    }
    return layer.addTo(map);
}

async function searchPhotonLocationResults(query, signal) {
    const response = await fetch(
        "https://photon.komoot.io/api/?limit=5&q=" +
        encodeURIComponent(query),
        { signal: signal }
    );
    if (!response.ok) {
        throw new Error(`Address search returned ${response.status}`);
    }

    const data = await response.json();
    return Array.isArray(data.features) ? data.features : [];
}

async function searchPhotonLocationWithFallback(query, signal) {
    const parts = query.split(",").map(function (part) {
        return part.trim();
    }).filter(Boolean);

    for (let partCount = parts.length; partCount > 0; partCount -= 1) {
        const candidate = parts.slice(0, partCount).join(", ");
        const features = await searchPhotonLocationResults(candidate, signal);
        if (features.length) {
            return features;
        }
    }

    return [];
}

function photonLocationLabel(feature) {
    const properties = feature.properties || {};
    return [
        properties.name,
        properties.street,
        properties.housenumber,
        properties.city || properties.locality,
        properties.state,
        properties.country
    ].filter(Boolean).join(", ");
}

function initializePickupPointPicker() {
    const mapElement = document.getElementById("pickupMap");
    const latitudeInput = document.getElementById("latitude");
    const longitudeInput = document.getElementById("longitude");
    const submitButton =
        document.getElementById("submitDonationButton");
    const confirmButton =
        document.getElementById("confirmPickupPointButton");
    const currentLocationButton =
        document.getElementById("useCurrentLocationButton");
    const statusElement =
        document.getElementById("pickupMapStatus");
    const summaryElement =
        document.getElementById("pickupPinSummary");
    const locationInput =
        document.getElementById("location");
    const searchInput =
        document.getElementById("pickupAddressSearch");
    const searchButton =
        document.getElementById("pickupAddressSearchButton");
    const resultsElement =
        document.getElementById("pickupSearchResults");

    if (
        !mapElement ||
        !latitudeInput ||
        !longitudeInput ||
        !submitButton ||
        !confirmButton ||
        !currentLocationButton ||
        !statusElement ||
        !summaryElement ||
        !locationInput ||
        !searchInput ||
        !searchButton ||
        !resultsElement
    ) {
        return null;
    }

    const setStatus = function (message, isError = false) {
        statusElement.textContent = message;
        statusElement.classList.toggle("error", isError);
    };
    let mapWarning = window.mapProviderError || "";
    if (mapWarning) {
        statusElement.dataset.mapWarning = mapWarning;
    }

    const clearConfirmedPoint = function () {
        latitudeInput.value = "";
        longitudeInput.value = "";
        submitButton.disabled = true;
        summaryElement.textContent = "";
    };

    const hasValidManualPoint = function () {
        const latitude = Number(latitudeInput.value);
        const longitude = Number(longitudeInput.value);
        return locationInput.value.trim().length > 0 &&
            latitudeInput.value !== "" &&
            longitudeInput.value !== "" &&
            Number.isFinite(latitude) &&
            Number.isFinite(longitude) &&
            latitude >= -90 &&
            latitude <= 90 &&
            longitude >= -180 &&
            longitude <= 180;
    };
    const updateManualPointState = function () {
        const valid = hasValidManualPoint();
        submitButton.disabled = !valid;
        if (valid) {
            const warning = statusElement.dataset.mapWarning || mapWarning;
            setStatus(
                warning
                    ? `${warning} Manual pickup address and coordinates are ready.`
                    : "Pickup address and coordinates are ready.",
                Boolean(warning)
            );
        }
    };
    if (mapElement.dataset.coordinateListenersBound !== "true") {
        [latitudeInput, longitudeInput, locationInput].forEach(function (input) {
            input.addEventListener("input", updateManualPointState);
        });
        mapElement.dataset.coordinateListenersBound = "true";
    }

    if (!window.L) {
        mapWarning = window.mapProviderError || "";
        if (mapWarning) {
            statusElement.dataset.mapWarning = mapWarning;
        }
        setStatus(
            mapWarning
                ? `${mapWarning} Pickup coordinates cannot be calculated until the map is available.`
                : "Map is loading. Search for the pickup address or select a point on the map.",
            Boolean(mapWarning)
        );
        updateManualPointState();
        return { hasConfirmedPoint: hasValidManualPoint };
    }

    statusElement.dataset.mapWarning = "";
    if (mapElement.dataset.pickupMapInitialized === "true") {
        setStatus("Map ready. Search for the pickup address or select a point.");
        return { hasConfirmedPoint: hasValidManualPoint };
    }

    mapElement.dataset.pickupMapInitialized = "true";
    const map = L.map(mapElement, { minZoom: 1 });
    map.fitWorld();
    map.setZoom(Math.max(map.getZoom(), 2), { animate: false });
    addOpenStreetMapLayer(map, function () {
        mapWarning =
            "OpenStreetMap tiles could not be loaded.";
        statusElement.dataset.mapWarning = mapWarning;
        setStatus(
            `${mapWarning} Address search may still work; review the selected pin before confirming.`,
            true
        );
    });
    setStatus("Map ready. Search for the pickup address or select a point.");

    let marker = null;
    let pendingPoint = null;
    let confirmed = false;
    let searchController = null;

    const setPendingPoint = function (latitude, longitude, source) {
        if (
            !Number.isFinite(latitude) ||
            !Number.isFinite(longitude) ||
            latitude < -90 ||
            latitude > 90 ||
            longitude < -180 ||
            longitude > 180
        ) {
            setStatus("The selected location has invalid coordinates.", true);
            return;
        }

        pendingPoint = L.latLng(latitude, longitude);
        confirmed = false;
        clearConfirmedPoint();

        if (!marker) {
            marker = L.marker(pendingPoint, { draggable: true }).addTo(map);
            marker.on("dragend", function () {
                const point = marker.getLatLng();
                setPendingPoint(point.lat, point.lng, "Moved pin");
            });
        } else {
            marker.setLatLng(pendingPoint);
        }

        confirmButton.disabled = false;
        map.setView(pendingPoint, Math.max(map.getZoom(), 16));
        setStatus(
            `${source}. Check the pin location, then confirm it.`
        );
    };

    map.on("click", function (event) {
        setPendingPoint(event.latlng.lat, event.latlng.lng, "Map point selected");
    });

    confirmButton.addEventListener("click", function () {
        if (!pendingPoint) {
            setStatus("Select a point on the map before confirming.", true);
            return;
        }

        latitudeInput.value = String(pendingPoint.lat);
        longitudeInput.value = String(pendingPoint.lng);
        confirmed = true;
        submitButton.disabled = false;
        summaryElement.textContent =
            `Confirmed pin: ${pendingPoint.lat.toFixed(6)}, ${pendingPoint.lng.toFixed(6)}`;
        setStatus("Pickup pin confirmed. You can submit the donation.");
    });

    locationInput.addEventListener("input", function () {
        if (confirmed) {
            confirmed = false;
            clearConfirmedPoint();
            confirmButton.disabled = !pendingPoint;
            setStatus(
                "Pickup address changed. Search again and confirm the new pin."
            );
        }
    });

    currentLocationButton.addEventListener("click", function () {
        if (!navigator.geolocation) {
            setStatus(
                "Location access is unavailable in this browser. Select your point on the map instead.",
                true
            );
            return;
        }

        currentLocationButton.disabled = true;
        setStatus("Requesting your current location…");
        navigator.geolocation.getCurrentPosition(
            function (position) {
                currentLocationButton.disabled = false;
                setPendingPoint(
                    position.coords.latitude,
                    position.coords.longitude,
                    "Current location found"
                );
            },
            function (error) {
                currentLocationButton.disabled = false;
                const messages = {
                    1: "Location permission was denied. Select your point on the map instead.",
                    2: "Your current location could not be determined. Select your point on the map instead.",
                    3: "Location lookup timed out. Select your point on the map instead."
                };
                setStatus(
                    messages[error.code] ||
                    "Location lookup failed. Select your point on the map instead.",
                    true
                );
            },
            {
                enableHighAccuracy: true,
                timeout: 12000,
                maximumAge: 0
            }
        );
    });

    searchButton.addEventListener("click", async function () {
        const query = searchInput.value.trim();
        resultsElement.replaceChildren();
        if (query.length < 3) {
            setStatus("Enter at least 3 characters to search for an address.", true);
            return;
        }

        if (searchController) {
            searchController.abort();
        }
        searchController = new AbortController();
        searchButton.disabled = true;
        setStatus("Searching addresses…");

        try {
            const features = await searchPhotonLocationWithFallback(
                query,
                searchController.signal
            );

            if (features.length === 0) {
                setStatus("No matching addresses found. Select the point on the map.", true);
                return;
            }

            features.forEach(function (feature) {
                const coordinates = feature.geometry?.coordinates;
                if (!Array.isArray(coordinates) || coordinates.length < 2) {
                    return;
                }

                const label = photonLocationLabel(feature);
                if (!label) {
                    return;
                }

                const item = document.createElement("li");
                const resultButton = document.createElement("button");
                resultButton.type = "button";
                resultButton.textContent = label;
                resultButton.addEventListener("click", function () {
                    locationInput.value = label;
                    setPendingPoint(
                        Number(coordinates[1]),
                        Number(coordinates[0]),
                        "Address selected"
                    );
                    setStatus(
                        "Address selected. Confirm the exact pin on the map before submitting."
                    );
                });
                item.appendChild(resultButton);
                resultsElement.appendChild(item);
            });

            if (resultsElement.childElementCount === 0) {
                setStatus("No usable address results. Select the point on the map.", true);
                return;
            }
            setStatus("Choose a result, then review and confirm its exact pin.");
        } catch (error) {
            if (error.name === "AbortError") {
                return;
            }
            console.error("Pickup address search failed:", error);
            setStatus(
                "Address search is unavailable. Select the point on the map instead.",
                true
            );
        } finally {
            searchButton.disabled = false;
        }
    });

    searchInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
            event.preventDefault();
            searchButton.click();
        }
    });

    return {
        hasConfirmedPoint: function () {
            return confirmed &&
                latitudeInput.value !== "" &&
                longitudeInput.value !== "";
        },
        setStatus: setStatus
    };
}

const donationForm =
    document.getElementById("donationForm");

if (donationForm) {
    const donationPointPicker = initializePickupPointPicker();
    const expiryInput = document.getElementById("expiry_time");
    if (expiryInput) {
        const now = new Date();
        const localNow = new Date(
            now.getTime() - now.getTimezoneOffset() * 60000
        );
        expiryInput.min = localNow.toISOString().slice(0, 16);
    }

    donationForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        const message = document.getElementById("message");
        const submitButton = donationForm.querySelector(
            'button[type="submit"]'
        );
        const showMessage = function (text, type) {
            if (message) {
                message.textContent = text;
                message.className = `message ${type}`;
                message.style.display = "block";
            }
        };

        if (!requireRole("donor")) {
            return;
        }

        if (!donationForm.reportValidity()) {
            return;
        }

        const latitudeValue = document.getElementById("latitude").value.trim();
        const longitudeValue = document.getElementById("longitude").value.trim();
        const latitude = Number(latitudeValue);
        const longitude = Number(longitudeValue);
        if (
            !donationPointPicker ||
            !donationPointPicker.hasConfirmedPoint() ||
            !latitudeValue ||
            !longitudeValue ||
            !Number.isFinite(latitude) ||
            !Number.isFinite(longitude) ||
            latitude < -90 ||
            latitude > 90 ||
            longitude < -180 ||
            longitude > 180
        ) {
            showMessage(
                "Search for the pickup address, choose the correct result, and confirm its map pin.",
                "error"
            );
            return;
        }

        const expiryValue = document.getElementById("expiry_time").value;
        const expiry = new Date(expiryValue);
        const now = new Date();
        if (Number.isNaN(expiry.getTime()) || expiry <= now) {
            showMessage("Expiry must be a valid time in the future.", "error");
            return;
        }

        const quantity = Number(document.getElementById("quantity").value);
        const donationAge = Number(
            document.getElementById("donation_age_hours").value || "0"
        );
        const servingsValue = document.getElementById("servings").value;
        const payload = {
            food_name: document.getElementById("food_name").value.trim(),
            food_type: document.getElementById("food_type").value,
            food_category: document.getElementById("food_category").value,
            quantity: quantity,
            unit: document.getElementById("quantity_unit").value,
            servings: servingsValue ? Number(servingsValue) : null,
            pickup_location: document.getElementById("location").value.trim(),
            latitude: latitude,
            longitude: longitude,
            expiry_time: expiry.toISOString(),
            description: document.getElementById("notes").value.trim(),
            storage_condition: document.getElementById("storage_condition").value,
            donation_age_hours: donationAge
        };

        if (!Number.isFinite(quantity) || quantity <= 0) {
            showMessage("Enter a quantity greater than zero.", "error");
            return;
        }
        if (!Number.isFinite(donationAge) || donationAge < 0) {
            showMessage("Food age must be zero or greater.", "error");
            return;
        }

        if (submitButton) {
            submitButton.disabled = true;
        }
        showMessage("Submitting donation…", "pending");

        try {
            const result = await apiRequest("/donations", {
                method: "POST",
                body: JSON.stringify(payload)
            });

            if (!result || !result.success) {
                showMessage(
                    result?.error || result?.message || "Donation could not be submitted.",
                    "error"
                );
                return;
            }

            showMessage("Donation submitted. Returning to your dashboard…", "success");
            window.setTimeout(function () {
                window.location.href = "dashboard.html";
            }, 700);
        } catch (error) {
            console.error("Donation submission failed:", error);
            showMessage("Could not reach the service. Check that the backend is running.", "error");
        } finally {
            if (submitButton) {
                submitButton.disabled = false;
            }
        }
    });
}

window.addEventListener("map-provider-ready", function () {
    if (document.getElementById("donationForm")) {
        initializePickupPointPicker();
    }
});

window.addEventListener("map-provider-failed", function () {
    if (document.getElementById("donationForm")) {
        initializePickupPointPicker();
    }

    const message = window.mapProviderError ||
        "Map resources could not be loaded. Map-based actions are unavailable.";
    ["pickupMapStatus", "routeStatus"].forEach(function (elementId) {
        const statusElement = document.getElementById(elementId);
        if (statusElement) {
            if (elementId === "pickupMapStatus") {
                statusElement.dataset.mapWarning = message;
            }
            statusElement.textContent = elementId === "pickupMapStatus"
                ? `${message} Search for and confirm a pickup point when the map is available.`
                : message;
            statusElement.classList.add("error");
        }
    });
});

if (window.mapProviderError) {
    window.dispatchEvent(new Event("map-provider-failed"));
}

async function waitForMapProvider() {
    if (window.mapProviderPromise) {
        const loaded = await window.mapProviderPromise;
        return loaded && window.L ? window.L : null;
    }
    return window.L || null;
}

async function loadDonorDashboard() {

    if (!requireRole("donor")) {
        return;
    }

    await loadDonorRewardPoints();

    const user =
        getLoggedInUser();

    showTableMessage("donationList", 8, "Loading your donations…");

    try {

        const result =
            await apiRequest(
                "/donations/my",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }


        if (!result.success) {
            showTableMessage(
                "donationList",
                7,
                result.error || "Could not load your donations."
            );
            return;
        }


        const donations =
            Array.isArray(result)
                ? result
                : (
                    result.donations ||
                    result.data ||
                    null
                );

        if (!Array.isArray(donations)) {
            showTableMessage(
                "donationList",
                7,
                "The service returned an invalid donation list."
            );
            return;
        }

        displayBackendDonations(
            donations
        );

        updateDonorStatisticsBackend(
            donations
        );


        const nameElements =
            document.querySelectorAll(
                ".dashboard-profile strong, .user-name"
            );


        nameElements.forEach(
            function (element) {

                if (user && user.name) {

                    element.textContent =
                        user.name;
                }
            }
        );


    } catch (error) {

        console.error(
            "Dashboard error:",
            error
        );
        showTableMessage(
            "donationList",
            7,
            "Could not reach the service. Check that the backend is running."
        );
    }
}


/* =========================================================
   DISPLAY DONOR DONATIONS
   ========================================================= */

function displayBackendDonations(
    donations
) {

    const tableBody =
        document.getElementById(
            "donationList"
        );


    if (!tableBody) {
        return;
    }


    tableBody.innerHTML = "";


    if (
        !Array.isArray(donations) ||
        donations.length === 0
    ) {

        showTableMessage("donationList", 8, "No donations yet.");

        return;
    }


    donations.forEach(
        function (donation) {

            const row =
                document.createElement(
                    "tr"
                );


            row.innerHTML = `
                <td>
                    🍱
                    ${escapeHTML(
                        donation.food_name
                    )}
                </td>

                <td>
                    ${escapeHTML(
                        donation.quantity
                    )}
                    ${escapeHTML(
                        donation.unit || "kg"
                    )}
                </td>

                <td>
                    ${formatDate(donation.created_at)}
                </td>

                <td>
                    ${escapeHTML(donation.pickup_location || "-")}
                </td>

                <td>
                    ${formatDate(donation.expiry_time)}
                </td>

                <td>
                    <span class="priority-badge ${getPriorityBadgeClass(donation.priority)}">
                        ${escapeHTML(donation.priority || "Unavailable")}
                    </span>
                    <small>${escapeHTML(formatConfidence(donation.priority_confidence))} confidence</small>
                </td>

                <td>
                    <span class="status ${getStatusClass(donation.status)}">
                        ${escapeHTML(donation.status || "AVAILABLE")}
                    </span>
                </td>
                <td></td>
            `;

            const qrCell = row.lastElementChild;
            if (
                String(donation.status || "").toUpperCase() ===
                "PICKUP_SCHEDULED"
            ) {
                const button = document.createElement("button");
                button.type = "button";
                button.className = "dashboard-action-button";
                button.textContent = "Show pickup QR";
                button.addEventListener("click", function () {
                    loadDonationPickupQR(donation.id, button);
                });
                qrCell.appendChild(button);
            } else {
                qrCell.textContent = "Available after volunteer assignment";
            }

            tableBody.appendChild(
                row
            );
        }
    );
}

async function loadDonationPickupQR(donationId, button) {
    if (!requireRole("donor")) {
        return;
    }

    const panel = document.getElementById("donorPickupQR");
    const restoreButton = setButtonPending(button, "Opening QR…");
    try {
        const result = await apiRequest(
            "/donations/" + encodeURIComponent(donationId) + "/qr",
            { method: "GET" }
        );
        if (!result || !result.success || !result.data) {
            if (panel) {
                panel.hidden = false;
                panel.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not generate the pickup QR.";
            }
            return;
        }

        if (!panel) {
            return;
        }
        const data = result.data;
        panel.replaceChildren();
        panel.hidden = false;
        const heading = document.createElement("h3");
        heading.textContent = "Volunteer pickup QR";
        const instructions = document.createElement("p");
        instructions.textContent =
            "Show this QR to the assigned volunteer. The same active QR remains available when you reopen this page. If scanning is unavailable, share the full payload below. It expires in 10 minutes.";
        const image = document.createElement("img");
        image.alt = "One-time pickup QR code";
        image.src = "data:image/png;base64," + data.qr_code;
        const payloadLabel = document.createElement("strong");
        payloadLabel.textContent = "Manual fallback payload";
        const payload = document.createElement("p");
        payload.className = "pickup-qr-payload";
        payload.textContent = data.payload;
        const copyButton = document.createElement("button");
        copyButton.type = "button";
        copyButton.className = "dashboard-action-button";
        copyButton.textContent = "Copy payload";
        copyButton.addEventListener("click", async function () {
            const feedback = document.getElementById("pickupQRFeedback");
            try {
                if (navigator.clipboard && window.isSecureContext) {
                    await navigator.clipboard.writeText(data.payload);
                } else {
                    const copyField = document.createElement("textarea");
                    copyField.value = data.payload;
                    copyField.setAttribute("readonly", "");
                    copyField.style.position = "fixed";
                    copyField.style.opacity = "0";
                    document.body.appendChild(copyField);
                    copyField.select();
                    const copied = document.execCommand("copy");
                    copyField.remove();
                    if (!copied) {
                        throw new Error("Clipboard copy was not available.");
                    }
                }
                if (feedback) {
                    feedback.textContent = "Pickup payload copied. Share it only with the assigned volunteer.";
                    feedback.className = "form-feedback success";
                }
            } catch (error) {
                console.error("Pickup QR copy failed:", error);
                if (feedback) {
                    feedback.textContent = "Could not copy the payload. Select and copy the full payload shown above.";
                    feedback.className = "form-feedback error";
                }
            }
        });
        const expiration = document.createElement("p");
        expiration.textContent = "Expires: " + formatDate(data.expires_at);
        const close = document.createElement("button");
        close.type = "button";
        close.className = "dashboard-action-button";
        close.textContent = "Hide QR";
        close.addEventListener("click", function () {
            panel.replaceChildren();
            panel.hidden = true;
        });
        panel.append(heading, instructions, image, payloadLabel, payload, copyButton, expiration, close);
    } catch (error) {
        console.error("Pickup QR generation error:", error);
        if (panel) {
            panel.hidden = false;
            panel.textContent = "Could not reach the service. Check that the backend is running.";
        }
    } finally {
        restoreButton();
    }
}


/* =========================================================
   DONOR STATISTICS
   ========================================================= */

function updateDonorStatisticsBackend(
    donations
) {

    if (!Array.isArray(donations)) {
        return;
    }


    const totalServings = donations.reduce(function (sum, donation) {
        return sum + (Number(donation.servings) || 0);
    }, 0);
    const quantitiesByUnit = donations.reduce(function (totals, donation) {
        const unit = String(donation.unit || "kg").trim() || "unit";
        const key = unit.toLowerCase();
        const quantity = Number(donation.quantity);
        if (Number.isFinite(quantity)) {
            totals.set(key, {
                label: unit,
                quantity: (totals.get(key)?.quantity || 0) + quantity
            });
        }
        return totals;
    }, new Map());
    const completedCount = donations.filter(function (donation) {
        return ["COMPLETED", "DELIVERED"].includes(
            String(donation.status || "").toUpperCase()
        );
    }).length;

    const values = {
        donorTotalDonations: donations.length,
        donorServings: totalServings,
        donorCompletedDonations: completedCount,
        donorFoodSaved: quantitiesByUnit.size
            ? Array.from(quantitiesByUnit.values()).map(function (total) {
                return `${total.quantity.toFixed(1)} ${total.label}`;
            }).join(", ")
            : "0",
        donorImpactServings: totalServings
    };
    Object.entries(values).forEach(function ([id, value]) {
        const element = document.getElementById(id);
        if (element) {
            element.textContent = value;
        }
    });
}


/* =========================================================
   NGO AVAILABLE DONATIONS
   ========================================================= */

async function loadNGOAvailableFood() {

    if (!requireRole("ngo")) {
        return;
    }

    showTableMessage("availableFoodList", 7, "Loading available donations…");

    try {

        const result =
            await apiRequest(
                "/ngo/available-donations",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }

        if (!result.success) {
            showTableMessage(
                "availableFoodList",
                7,
                result.error || "Could not load available donations."
            );
            return;
        }

        const donations =
            Array.isArray(result)
                ? result
                : (
                    result.donations ||
                    result.data ||
                    null
                );

        if (!Array.isArray(donations)) {
            showTableMessage(
                "availableFoodList",
                7,
                "The service returned an invalid donation list."
            );
            return;
        }

        await displayNGOAvailableFood(
            donations
        );


    } catch (error) {

        console.error(
            "NGO available food error:",
            error
        );
        showTableMessage(
            "availableFoodList",
            7,
            "Could not reach the service. Check that the backend is running."
        );
    }
}


/* =========================================================
   DISPLAY NGO AVAILABLE FOOD
   ========================================================= */
/* =========================================================
   DISPLAY NGO AVAILABLE FOOD
   ========================================================= */

async function displayNGOAvailableFood(
    donations
) {

    const tableBody =
        document.getElementById(
            "availableFoodList"
        );


    if (!tableBody) {
        return;
    }


    tableBody.innerHTML = "";


    if (
        !Array.isArray(donations) ||
        donations.length === 0
    ) {

        tableBody.innerHTML = `
            <tr>
                <td colspan="7"
                    style="text-align:center;">
                    No food donations are currently available.
                </td>
            </tr>
        `;

        return;
    }


    const loggedInUser =
        getLoggedInUser();

    const currentNgoId =
        loggedInUser
            ? Number(loggedInUser.id)
            : null;


    for (
        const donation of donations
    ) {

        let smartMatch = null;
        let smartMatchError = "";


        try {

            const matchResult =
                await apiRequest(
                    "/ngo/smart-matches/" +
                    donation.id,
                    {
                        method: "GET"
                    }
                );


            if (!matchResult || !matchResult.success) {
                smartMatchError =
                    matchResult?.error ||
                    matchResult?.message ||
                    "Matching service returned an error.";
            } else if (Array.isArray(matchResult.matches)) {

                smartMatch =
                    matchResult.matches.find(
                        function (match) {

                            return Number(
                                match.ngo_id
                            ) === currentNgoId;

                        }
                    );
                if (!smartMatch) {
                    smartMatchError =
                        "No matching NGO profile was returned.";
                }
            } else {
                smartMatchError = "Matching service returned an invalid response.";
            }

        } catch (error) {

            console.error(
                "Smart matching error:",
                donation.id,
                error
            );
            smartMatchError = "Could not contact the matching service.";

        }


        const priorityValue =
            String(donation.priority || "Unavailable").trim();

        const priorityClass =
            donation.priority
                ? getPriorityBadgeClass(priorityValue)
                : "priority-unavailable";


        let smartMatchHTML = `
            <div class="smart-match">
                🤖 ${escapeHTML(
                    smartMatchError || "Smart Match unavailable"
                )}
            </div>
        `;


        if (smartMatch) {

            const reasons =
                Array.isArray(
                    smartMatch.reasons
                )
                    ? smartMatch.reasons
                    : [];


            smartMatchHTML = `
                <div class="smart-match">
                    <strong>
                        🤖 Smart Match:
                        ${
                            Number.isFinite(Number(smartMatch.match_score))
                                ? `${escapeHTML(smartMatch.match_score)}/100`
                                : "Score unavailable"
                        }
                    </strong>

                    <div>
                        📍
                        ${
                            smartMatch.distance_km === null ||
                            smartMatch.distance_km === undefined
                                ? "Distance unavailable"
                                : `${escapeHTML(smartMatch.distance_km)} km away`
                        }
                    </div>

                    ${
                        reasons.length > 0
                            ? `
                                <div class="smart-match-reasons">
                                    ${reasons
                                        .map(
                                            function (reason) {
                                                return `
                                                    <div>
                                                        ✓
                                                        ${escapeHTML(
                                                            reason
                                                        )}
                                                    </div>
                                                `;
                                            }
                                        )
                                        .join("")
                                    }
                                </div>
                              `
                            : ""
                    }

                </div>
            `;

        }

        const donationDetailsHTML = `
            <details class="ngo-donation-details">
                <summary>View donation details</summary>
                <div>Type: ${escapeHTML(donation.food_type || "-")}</div>
                <div>Category: ${escapeHTML(donation.food_category || "-")}</div>
                <div>Storage: ${escapeHTML(donation.storage_condition || "-")}</div>
                <div>Servings: ${escapeHTML(donation.servings ?? "-")}</div>
                <div>Description: ${escapeHTML(donation.description || "-")}</div>
            </details>
        `;

        const row =
            document.createElement(
                "tr"
            );


        row.innerHTML = `
            <td>

                🍱
                ${escapeHTML(
                    donation.food_name
                )}

                ${smartMatchHTML}

                ${donationDetailsHTML}

            </td>

            <td>

                <span class="priority-badge ${priorityClass}">
                    ${escapeHTML(
                        priorityValue
                    )}
                </span>

            </td>

            <td>

                ${escapeHTML(
                    donation.quantity
                )}

                ${escapeHTML(
                    donation.unit ||
                    "kg"
                )}

            </td>

            <td>
                ${Number.isFinite(Number(donation.hours_left))
                    ? `${Number(donation.hours_left).toFixed(1)} hours`
                    : "-"}
            </td>

            <td>

                ${escapeHTML(
                    donation.pickup_location ||
                    "-"
                )}

            </td>

            <td>

                ${formatDate(
                    donation.expiry_time
                )}

            </td>

            <td>

                <button
                    class="accept-button"
                    onclick="acceptDonation(${donation.id}, this)">

                    Accept

                </button>

            </td>
        `;


        tableBody.appendChild(
            row
        );

    }

}
/* =========================================================
   NGO ACCEPT DONATION
   ========================================================= */

async function acceptDonation(
    donationId,
    button
) {

    if (!requireRole("ngo")) {
        return;
    }


    const confirmed =
        confirm(
            "Do you want to accept this food donation?"
        );


    if (!confirmed) {
        return;
    }

    const restoreButton =
        setButtonPending(button, "Claiming…");

    try {

        const result =
            await apiRequest(
                "/ngo/claim/" +
                donationId,
                {
                    method: "POST",

                    body: JSON.stringify({})
                }
            );


        if (!result) {
            return;
        }


        if (!result.success) {

            alert(
                "❌ " +
                (
                    result.error ||
                    result.message ||
                    result.detail ||
                    "Could not accept donation."
                )
            );

            if (result.status === 409) {
                await loadNGOAvailableFood();
            }
            return;
        }


        alert("Donation claimed. Choose a pickup method in My Requests.");

        await Promise.all([
            loadNGOAvailableFood(),
            loadNGOClaims(),
            loadNGODeliveryRoute()
        ]);


    } catch (error) {

        console.error(
            "Accept donation error:",
            error
        );

        alert(
            "❌ Could not connect to backend."
        );
    } finally {
        restoreButton();
    }
}

async function createDeliveryForDonation(
    donationId,
    pickupMethod,
    showFeedback = true,
    button
) {
    if (!requireRole("ngo")) {
        return false;
    }

    const restoreButton = setButtonPending(
        button,
        pickupMethod === "SELF_PICKUP" ? "Scheduling…" : "Requesting…"
    );

    try {
        const result = await apiRequest("/delivery", {
            method: "POST",
            body: JSON.stringify({
                donation_id: donationId,
                pickup_method: pickupMethod
            })
        });

        if (!result || !result.success) {
            if (showFeedback) {
                alert(result?.error || "Could not schedule this delivery.");
            }
            return false;
        }

        if (showFeedback) {
            alert(
                pickupMethod === "SELF_PICKUP"
                    ? "Self-pickup scheduled. Confirm receipt after your organization physically receives the food."
                    : "Volunteer delivery requested."
            );
            await Promise.all([loadNGOClaims(), loadNGODeliveryRoute()]);
        }
        return true;
    } catch (error) {
        console.error("Delivery scheduling failed:", error);
        if (showFeedback) {
            alert("Could not reach the service while scheduling delivery.");
        }
        return false;
    } finally {
        restoreButton();
    }
}


/* =========================================================
   NGO CLAIMS
   ========================================================= */

async function loadNGOClaims() {

    if (!requireRole("ngo")) {
        return;
    }

    showTableMessage("ngoRequestList", 5, "Loading your claims…");
    showTableMessage("pickupList", 3, "Loading deliveries…");

    try {

        const [result, deliveryResult] = await Promise.all([
            apiRequest("/ngo/claims", { method: "GET" }),
            apiRequest("/delivery/my-deliveries", { method: "GET" })
        ]);

        if (!result || !result.success) {
            if (result) {
                showTableMessage(
                    "ngoRequestList",
                    5,
                    result.error || "Could not load your claims."
                );
            }
            return;
        }

        if (!Array.isArray(result.data)) {
            showTableMessage(
                "ngoRequestList",
                5,
                "The service returned an invalid claims list."
            );
            return;
        }

        const claims = result.data;
        const deliveryError =
            !deliveryResult ||
            !deliveryResult.success ||
            !Array.isArray(deliveryResult.data)
                ? deliveryResult?.error ||
                    "The service returned an invalid delivery list."
                : "";
        const deliveries =
            deliveryResult &&
            deliveryResult.success &&
            Array.isArray(deliveryResult.data)
                ? deliveryResult.data
                : [];
        updateNGODashboardStatistics(claims, deliveries);
        displayNGOClaims(claims, deliveries, deliveryError);
        displayNGODeliveries(claims, deliveries, deliveryError);


    } catch (error) {

        console.error(
            "NGO claims error:",
            error
        );
        showTableMessage(
            "ngoRequestList",
            5,
            "Could not reach the service. Check that the backend is running."
        );
    }
}

async function refreshNGODashboard() {
    await Promise.all([
        loadNGOAvailableFood(),
        loadNGOClaims(),
        loadNGOFoodRequests(),
        loadNGODeliveryRoute()
    ]);
}


/* =========================================================
   DISPLAY NGO CLAIMS
   ========================================================= */

function updateNGODashboardStatistics(claims, deliveries) {
    const completedDonationIds = new Set(
        deliveries
            .filter(function (delivery) {
                return String(delivery.status || "").toUpperCase() === "DELIVERED";
            })
            .map(function (delivery) {
                return Number(delivery.donation_id);
            })
    );
    const completedDonations = claims
        .map(function (claim) {
            return claim.donation;
        })
        .filter(function (donation) {
            return donation &&
                (String(donation.status || "").toUpperCase() === "COMPLETED" ||
                    completedDonationIds.has(Number(donation.id)));
        });
    const completedServings = completedDonations.reduce(function (total, donation) {
        return total + (Number(donation.servings) || 0);
    }, 0);
    const completedKg = completedDonations.reduce(function (total, donation) {
        return String(donation.unit || "kg").toLowerCase() === "kg"
            ? total + (Number(donation.quantity) || 0)
            : total;
    }, 0);
    const activePickups = deliveries.filter(function (delivery) {
        return String(delivery.status || "").toUpperCase() !== "DELIVERED";
    }).length;

    const values = {
        ngoFoodReceived: completedDonations.length,
        ngoMeals: completedServings,
        ngoPeople: activePickups,
        ngoFoodKg: `${completedKg.toFixed(1)} kg`,
        ngoImpactMeals: completedServings
    };
    Object.entries(values).forEach(function ([id, value]) {
        const element = document.getElementById(id);
        if (element) {
            element.textContent = value;
        }
    });
}

function displayNGOClaims(
    claims,
    deliveries,
    deliveryError = ""
) {

    const tableBody =
        document.getElementById(
            "ngoRequestList"
        );


    if (!tableBody) {
        return;
    }


    tableBody.innerHTML = "";


    if (
        !Array.isArray(claims) ||
        claims.length === 0
    ) {

        tableBody.innerHTML = `
            <tr>
                <td colspan="5"
                    style="text-align:center;">
                    No claims yet.
                </td>
            </tr>
        `;

        return;
    }


    claims.forEach(function (claim) {
            const donation = claim.donation || {};
            const delivery = deliveries.find(function (item) {
                return Number(item.donation_id) === Number(donation.id);
            });
            const pickupMethod = delivery
                ? String(delivery.pickup_method || "").toUpperCase()
                : "";
            let action = "—";

            if (deliveryError) {
                action = "Delivery status unavailable. Refresh to try again.";
            } else if (!delivery) {
                action = `
                    <button class="accept-button"
                            onclick="createDeliveryForDonation(${Number(donation.id)}, 'SELF_PICKUP', true, this)">
                        Self Pickup
                    </button>
                    <button class="accept-button"
                            onclick="createDeliveryForDonation(${Number(donation.id)}, 'VOLUNTEER', true, this)">
                        Request Volunteer
                    </button>
                `;
            } else if (
                pickupMethod === "SELF_PICKUP" &&
                delivery.status === "PENDING"
            ) {
                action = `
                    <button class="accept-button"
                            onclick="confirmSelfPickupReceipt(${Number(delivery.id)}, this)">
                        Confirm pickup and receipt
                    </button>
                `;
            } else if (
                pickupMethod === "VOLUNTEER" &&
                delivery.status === "PENDING"
            ) {
                action = "Waiting for a volunteer to accept.";
            }

            const row =
                document.createElement(
                    "tr"
                );


            row.innerHTML = `
                <td>
                    <strong>${escapeHTML(donation.food_name || "Donation")}</strong>
                    <small> · ${escapeHTML(donation.quantity)} ${escapeHTML(donation.unit || "kg")}</small>
                    <small> · Donation ${escapeHTML(donation.status || "-")}</small>
                </td>

                <td>
                    <span class="status ${getStatusClass(claim.status)}">
                        ${escapeHTML(claim.status || "ACCEPTED")}
                    </span>
                </td>

                <td>
                    ${formatDate(claim.claimed_at)}
                </td>

                <td>
                    ${deliveryError
                        ? `<span class="form-feedback error">${escapeHTML(deliveryError)}</span>`
                        : delivery
                        ? `<span class="status ${getStatusClass(delivery.status)}">${escapeHTML(pickupMethod.replace("_", " ") || "Pickup")} · ${escapeHTML(delivery.status)}</span>`
                        : "Not scheduled"}
                </td>

                <td>
                    ${action}
                </td>
            `;

            if (
                !deliveryError &&
                delivery &&
                String(delivery.status || "").toUpperCase() === "DELIVERED"
            ) {
                const actionCell = row.lastElementChild;
                const detailsButton = document.createElement("button");
                detailsButton.type = "button";
                detailsButton.className = "accept-button";
                detailsButton.textContent = "View details";
                detailsButton.addEventListener("click", function () {
                    showNGODeliveryDetails(donation, claim, delivery);
                });
                actionCell.replaceChildren(detailsButton);
            }
            tableBody.appendChild(
                row
            );
        }
    );
}

function showNGODeliveryDetails(donation, claim, delivery) {
    const dialog = document.getElementById("ngoDeliveryDetailsDialog");
    const detailsList = document.getElementById("ngoDeliveryDetailsList");
    if (!dialog || !detailsList) {
        console.error("Delivery details dialog is unavailable.");
        return;
    }

    const details = [
        ["Food", donation.food_name],
        ["Quantity", [donation.quantity, donation.unit].filter(Boolean).join(" ")],
        ["Servings", donation.servings],
        ["Description", donation.description],
        ["Pickup method", String(delivery.pickup_method || "").replace("_", " ")],
        ["Claim status", claim.status],
        ["Delivery status", delivery.status],
        ["Claimed", formatDate(claim.claimed_at)],
        ["Pickup location", delivery.pickup_location || donation.pickup_location],
        ["Delivery location", delivery.delivery_location],
        ["Delivered", formatDate(delivery.actual_delivery_time || donation.completed_at)],
        ["Reward points", donation.reward_points]
    ];

    detailsList.replaceChildren();
    details.forEach(function ([label, value]) {
        const term = document.createElement("dt");
        term.textContent = label;
        const description = document.createElement("dd");
        description.textContent =
            value === null || value === undefined || value === ""
                ? "-"
                : String(value);
        detailsList.append(term, description);
    });

    const title = dialog.querySelector("h2");
    if (title) {
        title.textContent = `Delivery details · ${donation.food_name || "Donation"}`;
    }
    dialog.showModal();
}

function closeNGODeliveryDetails() {
    const dialog = document.getElementById("ngoDeliveryDetailsDialog");
    if (dialog?.open) {
        dialog.close();
    }
}

function displayNGODeliveries(claims, deliveries, deliveryError = "") {
    const tableBody = document.getElementById("pickupList");
    if (!tableBody) {
        return;
    }

    if (deliveryError) {
        showTableMessage("pickupList", 3, deliveryError);
        return;
    }

    const claimsByDonation = new Map(
        claims.map(function (claim) {
            return [Number(claim.donation?.id), claim.donation];
        })
    );
    tableBody.replaceChildren();
    if (deliveries.length === 0) {
        showTableMessage("pickupList", 3, "No pickups scheduled.");
        return;
    }

    deliveries.forEach(function (delivery) {
        const donation = claimsByDonation.get(Number(delivery.donation_id)) || {};
        const row = document.createElement("tr");
        row.innerHTML = `
            <td>${escapeHTML(donation.food_name || `Donation #${delivery.donation_id}`)}</td>
            <td>${escapeHTML(delivery.pickup_location || "-")}</td>
            <td>${escapeHTML(delivery.pickup_method || "VOLUNTEER")} · ${escapeHTML(delivery.status || "-")}</td>
        `;
        tableBody.appendChild(row);
    });
}

async function confirmSelfPickupReceipt(deliveryId, button) {
    if (!requireRole("ngo")) {
        return;
    }
    if (!confirm("Confirm that your organization physically collected and received this donation?")) {
        return;
    }

    const restoreButton =
        setButtonPending(button, "Confirming receipt…");

    try {
        const result = await apiRequest(
            `/delivery/${deliveryId}/confirm-receipt`,
            {
                method: "POST",
                body: JSON.stringify({})
            }
        );
        if (!result || !result.success) {
            alert(result?.error || "Could not confirm pickup receipt.");
            return;
        }

        alert(
            `Receipt confirmed. ${Number(result.reward_points_awarded) || 0} donor reward points awarded.`
        );
        await Promise.all([
            loadNGOClaims(),
            loadNGODeliveryRoute()
        ]);
    } catch (error) {
        console.error("Self-pickup receipt confirmation failed:", error);
        alert("Could not reach the service while confirming receipt.");
    } finally {
        restoreButton();
    }
}


/* =========================================================
   NGO FOOD REQUEST
   ========================================================= */

const foodRequestForm =
    document.getElementById(
        "foodRequestForm"
    );


if (foodRequestForm) {

    foodRequestForm.addEventListener(
        "submit",
        async function (event) {

            event.preventDefault();


            if (!requireRole("ngo")) {
                return;
            }


            const foodElement =
                document.getElementById(
                    "requiredFood"
                );

            const quantityElement =
                document.getElementById(
                    "requiredQuantity"
                );

            const servingsElement =
                document.getElementById(
                    "requiredServings"
                );

            const urgencyElement =
                document.getElementById(
                    "urgency"
                );

            const message =
                document.getElementById(
                    "requestMessage"
                );
            const submitButton =
                foodRequestForm.querySelector('button[type="submit"]');


            const foodType =
                foodElement
                    ? foodElement.value.trim()
                    : "";

            const quantity =
                quantityElement
                    ? parseFloat(
                        quantityElement.value
                    )
                    : NaN;

            const servings =
                servingsElement
                    ? parseInt(
                        servingsElement.value
                    ) || null
                    : null;

            const urgency =
                urgencyElement
                    ? urgencyElement.value
                    : "NORMAL";


            if (!foodType) {

                message.textContent =
                    "❌ Please enter required food.";

                message.style.color =
                    "#d32f2f";

                return;
            }


            if (
                isNaN(quantity) ||
                quantity <= 0
            ) {

                message.textContent =
                    "❌ Please enter a valid quantity.";

                message.style.color =
                    "#d32f2f";

                return;
            }

            const restoreButton =
                setButtonPending(submitButton, "Submitting…");
            message.textContent = "Submitting your food request…";
            message.className = "form-feedback pending";

            try {

                const result =
                    await apiRequest(
                        "/ngo/food-request",
                        {
                            method: "POST",

                            body: JSON.stringify({
                                food_type:
                                    foodType,

                                quantity_required:
                                    quantity,

                                servings_required:
                                    servings,

                                urgency:
                                    urgency
                            })
                        }
                    );


                if (
                    !result ||
                    !result.success
                ) {

                    message.textContent =
                        (
                            result?.error ||
                            result?.message ||
                            "Request failed."
                        );

                    message.className = "form-feedback error";

                    return;
                }

                message.textContent =
                    "Food request submitted successfully.";
                message.className = "form-feedback success";


                foodRequestForm.reset();
                await loadNGOFoodRequests();


            } catch (error) {

                console.error(
                    "Food request error:",
                    error
                );

                message.textContent =
                    "Could not reach the service. Check that the backend is running.";
                message.className = "form-feedback error";
            } finally {
                restoreButton();
            }
        }
    );
}


/* =========================================================
   NGO FOOD REQUESTS
   ========================================================= */

async function loadNGOFoodRequests() {

    if (!requireRole("ngo")) {
        return;
    }

    const list = document.getElementById("ngoFoodRequestList") ||
        document.getElementById("needFoodRequestList");
    if (list) {
        showTableMessage(list.id, 4, "Loading your food requests…");
    }

    try {

        const result =
            await apiRequest(
                "/ngo/food-requests",
                {
                    method: "GET"
                }
            );


        if (!result) {
            if (list) {
                showTableMessage(list.id, 4, "Could not load your food requests.");
            }
            return;
        }


        if (!result.success || !Array.isArray(result.data)) {
            if (list) {
                showTableMessage(
                    list.id,
                    4,
                    result.error || "Could not load your food requests."
                );
            }
            return;
        }

        displayNGOFoodRequests(result.data);


    } catch (error) {

        console.error(
            "Food requests error:",
            error
        );
        if (list) {
            showTableMessage(
                list.id,
                4,
                "Could not reach the service. Check that the backend is running."
            );
        }
    }
}

function displayNGOFoodRequests(requests) {
    const list = document.getElementById("ngoFoodRequestList") ||
        document.getElementById("needFoodRequestList");
    if (!list) {
        return;
    }

    list.replaceChildren();
    if (requests.length === 0) {
        showTableMessage(list.id, 4, "No food requests yet.");
        return;
    }

    requests.forEach(function (request) {
        const row = document.createElement("tr");
        row.innerHTML = `
            <td>${escapeHTML(request.food_type)}</td>
            <td>${escapeHTML(request.quantity_required)}</td>
            <td>${escapeHTML(request.servings_required ?? "—")}</td>
            <td>${escapeHTML(request.urgency)} · ${escapeHTML(request.status)}</td>
        `;
        list.appendChild(row);
    });
}


/* =========================================================
   NEED FOOD PAGE
   ========================================================= */

async function loadNeedFood() {

    if (!requireRole("ngo")) {
        return;
    }

    const container = document.getElementById("needFoodList");
    if (container) {
        container.textContent = "Loading available donations…";
    }

    try {

        const result =
            await apiRequest(
                "/ngo/available-donations",
                {
                    method: "GET"
                }
            );


        if (!result) {
            if (container) {
                container.textContent = "Could not load available donations.";
            }
            return;
        }

        if (!result.success) {
            if (container) {
                container.textContent =
                    result.error || "Could not load available donations.";
            }
            return;
        }

        const donations =
            Array.isArray(result)
                ? result
                : (
                    result.donations ||
                    result.data ||
                    []
                );


        displayNeedFoodBackend(
            donations
        );
        await loadNGOFoodRequests();


    } catch (error) {

        console.error(
            "Need food error:",
            error
        );
        if (container) {
            container.textContent =
                "Could not reach the service. Check that the backend is running.";
        }
    }
}


/* =========================================================
   DISPLAY NEED FOOD
   ========================================================= */

function displayNeedFoodBackend(
    donations
) {

    const container =
        document.getElementById(
            "needFoodList"
        );


    if (!container) {
        return;
    }


    container.innerHTML = "";


    if (
        !Array.isArray(donations) ||
        donations.length === 0
    ) {

        container.innerHTML = `
            <div class="no-food-message">
                <div>🍱</div>

                <h3>
                    No food available right now
                </h3>

                <p>
                    New surplus food donations
                    will appear here when available.
                </p>
            </div>
        `;

        return;
    }


    donations.forEach(
        function (donation) {

            const card =
                document.createElement(
                    "div"
                );


            card.className =
                "available-food-card";


            card.innerHTML = `
                <div class="food-card-icon">
                    🍱
                </div>

                <span class="food-status">
                    ● Available
                </span>

                <h3>
                    ${escapeHTML(
                        donation.food_name
                    )}
                </h3>

                <p>
                    🍽️
                    ${escapeHTML(
                        donation.quantity
                    )}
                    ${escapeHTML(
                        donation.unit ||
                        "kg"
                    )}
                </p>

                <p>
                    📍
                    ${escapeHTML(
                        donation.pickup_location ||
                        "-"
                    )}
                </p>

                <p>
                    ⏰ Best before:
                    ${formatDate(
                        donation.expiry_time
                    )}
                </p>

                <button
                    class="food-request-button"
                    onclick="requestAvailableFood(${donation.id}, this)">
                    Use in food request
                </button>
            `;


            container.appendChild(
                card
            );
        }
    );
}


/* =========================================================
   SELECT FOOD FOR REQUEST
   ========================================================= */

async function requestAvailableFood(
    donationId,
    button
) {

    if (!requireRole("ngo")) {
        return;
    }

    const restoreButton = setButtonPending(button, "Loading donation…");
    try {

        const result =
            await apiRequest(
                "/donations/" +
                donationId,
                {
                    method: "GET"
                }
            );


        if (!result || !result.success) {
            const message = document.getElementById("requestMessage");
            if (message) {
                message.textContent =
                    result?.error || "Could not load the selected donation.";
                message.className = "form-feedback error";
            }
            return;
        }


        const donation =
            result.donation ||
            result.data ||
            result;


        const foodInput =
            document.getElementById(
                "requiredFood"
            );


        if (foodInput) {

            foodInput.value =
                donation.food_name ||
                "";

            const section =
                document.getElementById(
                    "request-food"
                );

            if (section) {

                section.scrollIntoView({
                    behavior: "smooth"
                });
            }


            const message =
                document.getElementById(
                    "requestMessage"
                );

            if (message) {

                message.textContent =
                    "✅ Food selected: " +
                    (
                        donation.food_name ||
                        ""
                    );

                message.style.color =
                    "#2e7d32";
            }
        }


    } catch (error) {

        console.error(
            "Food selection error:",
            error
        );

        alert(
            "Could not load food details."
        );
    } finally {
        restoreButton();
    }
}


/* =========================================================
   VOLUNTEER PROFILE
   ========================================================= */

const volunteerProfileForm =
    document.getElementById(
        "volunteerProfileForm"
    );


if (volunteerProfileForm) {
    const locationButton =
        document.getElementById("volunteerUseLocation");
    const latitudeElement =
        document.getElementById("volunteerLatitude");
    const longitudeElement =
        document.getElementById("volunteerLongitude");
    const messageElement =
        document.getElementById("volunteerProfileMessage");

    if (locationButton) {
        locationButton.addEventListener("click", function () {
            if (!navigator.geolocation) {
                if (messageElement) {
                    messageElement.textContent =
                        "Location access is unavailable in this browser.";
                    messageElement.className = "form-feedback error";
                }
                return;
            }

            locationButton.disabled = true;
            if (messageElement) {
                messageElement.textContent = "Finding your location…";
                messageElement.className = "form-feedback pending";
            }

            navigator.geolocation.getCurrentPosition(
                function (position) {
                    locationButton.disabled = false;
                    if (latitudeElement && longitudeElement) {
                        latitudeElement.value =
                            String(position.coords.latitude);
                        longitudeElement.value =
                            String(position.coords.longitude);
                    }
                    if (messageElement) {
                        messageElement.textContent =
                            "Coordinates filled from your current location. Save your profile to keep them.";
                        messageElement.className = "form-feedback success";
                    }
                },
                function (error) {
                    locationButton.disabled = false;
                    const messages = {
                        1: "Location permission was denied. Allow access in your browser settings and try again.",
                        2: "Your location could not be determined. Try again where GPS or network location is available.",
                        3: "Location lookup timed out. Please try again."
                    };
                    if (messageElement) {
                        messageElement.textContent =
                            messages[error.code] ||
                            "Location lookup failed. Please try again.";
                        messageElement.className = "form-feedback error";
                    }
                },
                {
                    enableHighAccuracy: true,
                    timeout: 12000,
                    maximumAge: 60000
                }
            );
        });
    }

    volunteerProfileForm.addEventListener(
        "submit",
        async function (event) {

            event.preventDefault();


            if (!requireRole("volunteer")) {
                return;
            }

            if (!volunteerProfileForm.reportValidity()) {
                return;
            }
            const vehicleElement =
                document.getElementById(
                    "vehicleType"
                );

            const phoneElement =
                document.getElementById(
                    "volunteerPhone"
                );

            const cityElement =
                document.getElementById(
                    "volunteerCity"
                );
            const latitudeValue = latitudeElement?.value.trim() || "";
            const longitudeValue = longitudeElement?.value.trim() || "";
            if (Boolean(latitudeValue) !== Boolean(longitudeValue)) {
                if (messageElement) {
                    messageElement.textContent =
                        "Enter both coordinates, or leave both blank.";
                    messageElement.className = "form-feedback error";
                }
                return;
            }

            const latitude = latitudeValue ? Number(latitudeValue) : null;
            const longitude = longitudeValue ? Number(longitudeValue) : null;
            if (
                (latitude !== null && (!Number.isFinite(latitude) || latitude < -90 || latitude > 90)) ||
                (longitude !== null && (!Number.isFinite(longitude) || longitude < -180 || longitude > 180))
            ) {
                if (messageElement) {
                    messageElement.textContent = "Enter valid latitude and longitude values.";
                    messageElement.className = "form-feedback error";
                }
                return;
            }

            const payload = {
                vehicle_type: vehicleElement?.value || "",
                phone: phoneElement?.value.trim() || "",
                city: cityElement?.value.trim() || "",
                latitude: latitude,
                longitude: longitude
            };
            const submitButton =
                volunteerProfileForm.querySelector('button[type="submit"]');
            const restoreButton =
                setButtonPending(submitButton, "Saving profile…");

            try {

                if (messageElement) {
                    messageElement.textContent = "Saving profile…";
                    messageElement.className = "form-feedback pending";
                }
                const result =
                    await apiRequest(
                        "/volunteer/profile",
                        {
                            method: volunteerProfileForm.dataset.profileExists === "true"
                                ? "PUT"
                                : "POST",
                            body: JSON.stringify(payload)
                        }
                    );


                if (!result || !result.success) {
                    if (messageElement) {
                        messageElement.textContent =
                            result?.error || "Profile could not be saved.";
                        messageElement.className = "form-feedback error";
                    }
                    return;
                }

                volunteerProfileForm.dataset.profileExists = "true";
                if (messageElement) {
                    messageElement.textContent = "Volunteer profile saved.";
                    messageElement.className = "form-feedback success";
                }


            } catch (error) {

                console.error(
                    "Volunteer profile error:",
                    error
                );

                if (messageElement) {
                    messageElement.textContent =
                        "Could not reach the service. Check that the backend is running.";
                    messageElement.className = "form-feedback error";
                }
            } finally {
                restoreButton();
            }
        }
    );
}


/* =========================================================
   VOLUNTEER AVAILABLE DELIVERIES
   ========================================================= */

function showVolunteerListMessage(containerId, text, type = "empty") {
    const container = document.getElementById(containerId);
    if (!container) {
        return;
    }

    const message = document.createElement("p");
    message.className = `volunteer-empty-state ${type}`;
    message.textContent = text;
    container.replaceChildren(message);
}

async function loadAvailableDeliveries() {

    if (!requireRole("volunteer")) {
        return;
    }

    showVolunteerListMessage(
        "availableDeliveryList",
        "Loading available deliveries…",
        "pending"
    );

    try {

        const result =
            await apiRequest(
                "/volunteer/available-deliveries",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }

        if (!result.success) {
            showVolunteerListMessage(
                "availableDeliveryList",
                result.error || "Could not load available deliveries.",
                "error"
            );
            return;
        }

        const deliveries =
            Array.isArray(result)
                ? result
                : (
                    result.deliveries ||
                    result.data ||
                    null
                );

        if (!Array.isArray(deliveries)) {
            showVolunteerListMessage(
                "availableDeliveryList",
                "The service returned an invalid delivery list.",
                "error"
            );
            return;
        }

        displayAvailableDeliveries(
            deliveries
        );


    } catch (error) {

        console.error(
            "Available deliveries error:",
            error
        );
        showVolunteerListMessage(
            "availableDeliveryList",
            "Could not reach the service. Check that the backend is running.",
            "error"
        );
    }
}


/* =========================================================
   DISPLAY AVAILABLE DELIVERIES
   ========================================================= */

function displayAvailableDeliveries(
    deliveries
) {

    const container =
        document.getElementById(
            "availableDeliveryList"
        );


    if (!container) {
        return;
    }


    container.innerHTML = "";


    if (
        !Array.isArray(deliveries) ||
        deliveries.length === 0
    ) {

        showVolunteerListMessage(
            "availableDeliveryList",
            "No deliveries are available right now."
        );

        return;
    }


    deliveries.forEach(
        function (delivery) {

            const item =
                document.createElement(
                    "div"
                );


            item.className =
                "delivery-card";


            item.innerHTML = `
                <h3>
                    🚚 Delivery #${escapeHTML(
                        delivery.id
                    )}
                </h3>

                <p>
                    📦 Donation:
                    ${escapeHTML(
                        delivery.donation_id
                    )}
                </p>

                <p>
                    📍 Pickup:
                    ${escapeHTML(
                        delivery.pickup_location ||
                        "-"
                    )}
                </p>

                <p>
                    🏠 Delivery:
                    ${escapeHTML(
                        delivery.delivery_location ||
                        "-"
                    )}
                </p>

                <p>
                    Status:
                    ${escapeHTML(
                        delivery.status ||
                        "PENDING"
                    )}
                </p>

                <button
                    onclick="acceptDelivery(${delivery.id}, this)">
                    Accept Delivery
                </button>
            `;


            container.appendChild(
                item
            );
        }
    );
}


/* =========================================================
   VOLUNTEER MY DELIVERIES
   ========================================================= */

async function loadMyDeliveries() {

    if (!requireRole("volunteer")) {
        return;
    }

    showVolunteerListMessage(
        "myDeliveryList",
        "Loading your deliveries…",
        "pending"
    );

    try {

        const result =
            await apiRequest(
                "/volunteer/my-deliveries",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }

        if (!result.success) {
            showVolunteerListMessage(
                "myDeliveryList",
                result.error || "Could not load your deliveries.",
                "error"
            );
            return;
        }

        const deliveries =
            Array.isArray(result)
                ? result
                : (
                    result.deliveries ||
                    result.data ||
                    null
                );

        if (!Array.isArray(deliveries)) {
            showVolunteerListMessage(
                "myDeliveryList",
                "The service returned an invalid delivery list.",
                "error"
            );
            return;
        }

        displayMyDeliveries(
            deliveries
        );
        populateDeliveryRouteSelector(deliveries, "volunteer");


    } catch (error) {

        console.error(
            "My deliveries error:",
            error
        );
        showVolunteerListMessage(
            "myDeliveryList",
            "Could not reach the service. Check that the backend is running.",
            "error"
        );
        populateDeliveryRouteSelector([], "volunteer");
    }
}


/* =========================================================
   DISPLAY MY DELIVERIES
   ========================================================= */

function displayMyDeliveries(
    deliveries
) {

    const container =
        document.getElementById(
            "myDeliveryList"
        );


    if (!container) {
        return;
    }


    container.innerHTML = "";


    if (
        !Array.isArray(deliveries) ||
        deliveries.length === 0
    ) {

        showVolunteerListMessage(
            "myDeliveryList",
            "You have no deliveries yet."
        );

        return;
    }


    deliveries.forEach(
        function (delivery) {

            const item =
                document.createElement(
                    "div"
                );
            const status =
                String(delivery.status || "")
                    .toUpperCase();
            let nextAction = "";

            if (status === "ASSIGNED") {
                nextAction =
                    `<div class="pickup-qr-entry">
                        <p>Ask the donor to open <strong>My donations</strong> on their dashboard, choose <strong>Show pickup QR</strong>, then scan it or have them share the full payload below.</p>
                        <label for="pickupQrInput${Number(delivery.id)}">Enter the donor's full pickup QR payload (manual fallback)</label>
                        <input id="pickupQrInput${Number(delivery.id)}" type="text" autocomplete="off" spellcheck="false"
                               placeholder="foodredistribute://handover/…" aria-label="Pickup QR payload for delivery ${Number(delivery.id)}">
                        <button type="button" data-pickup-delivery="${Number(delivery.id)}">Verify pickup QR</button>
                        <p class="form-feedback pickup-qr-feedback" role="status" aria-live="polite"></p>
                    </div>`;
            } else if (status === "PICKED_UP") {
                nextAction =
                    `<button type="button" onclick="startDelivery(${Number(delivery.id)}, this)">Start delivery</button>`;
            } else if (status === "IN_TRANSIT") {
                nextAction =
                    `<button type="button" onclick="completeDelivery(${Number(delivery.id)}, this)">Complete delivery</button>`;
            }


            item.className =
                "delivery-card";


            item.innerHTML = `
                <h3>
                    🚚 Delivery #${escapeHTML(
                        delivery.id
                    )}
                </h3>

                <p>
                    📦 Donation:
                    ${escapeHTML(
                        delivery.donation_id
                    )}
                </p>

                <p>
                    📍 Pickup:
                    ${escapeHTML(
                        delivery.pickup_location ||
                        "-"
                    )}
                </p>

                <p>
                    🏠 Delivery:
                    ${escapeHTML(
                        delivery.delivery_location ||
                        "-"
                    )}
                </p>

                <p>
                    Status:
                    <strong>
                        ${escapeHTML(
                            delivery.status ||
                            "-"
                        )}
                    </strong>
                </p>

                <div class="delivery-actions">
                    ${nextAction || "<span>No further volunteer action is available.</span>"}
                </div>
            `;


            container.appendChild(
                item
            );
            const pickupButton = item.querySelector("[data-pickup-delivery]");
            if (pickupButton) {
                const input = item.querySelector("#pickupQrInput" + Number(delivery.id));
                const feedback = item.querySelector(".pickup-qr-feedback");
                pickupButton.addEventListener("click", function () {
                    pickupDelivery(Number(delivery.id), input, pickupButton, feedback);
                });
                input.addEventListener("keydown", function (event) {
                    if (event.key === "Enter") {
                        pickupDelivery(Number(delivery.id), input, pickupButton, feedback);
                    }
                });
            }
        }
    );
}


/* =========================================================
   ACCEPT DELIVERY
   ========================================================= */

async function acceptDelivery(
    deliveryId,
    button
) {

    if (!requireRole("volunteer")) {
        return;
    }


    const restoreButton = setButtonPending(button, "Accepting…");
    try {

        const result =
            await apiRequest(
                "/volunteer/delivery/" +
                deliveryId +
                "/accept",
                {
                    method: "POST",
                    body: JSON.stringify({})
                }
            );


        if (!result) {
            return;
        }


        if (
            !result.ok &&
            !result.success
        ) {

            alert(
                "❌ " +
                (
                    result.error ||
                    result.message ||
                    result.detail ||
                    "Could not accept delivery."
                )
            );

            return;
        }


        alert(
            "✅ Delivery accepted!"
        );


        await Promise.all([
            loadAvailableDeliveries(),
            loadMyDeliveries()
        ]);


    } catch (error) {

        console.error(
            "Accept delivery error:",
            error
        );

        alert(
            "❌ Could not connect to backend."
        );
    } finally {
        restoreButton();
    }
}


/* =========================================================
   PICKUP DELIVERY
   ========================================================= */

async function pickupDelivery(
    deliveryId,
    qrInput,
    button,
    cardFeedback
) {

    if (!requireRole("volunteer")) {
        return;
    }


    const feedback = cardFeedback || document.getElementById("pickupQRStatus");
    const qrPayload = qrInput && qrInput.value.trim();
    if (!qrPayload) {
        if (feedback) {
            feedback.textContent = "Enter or scan the donor pickup QR payload first.";
            feedback.className = "form-feedback error";
        }
        return;
    }

    const restoreButton = setButtonPending(button, "Verifying QR…");
    try {

        const result =
            await apiRequest(
                "/volunteer/delivery/" +
                deliveryId +
                "/pickup",
                {
                    method: "POST",
                    body: JSON.stringify({ qr_payload: qrPayload })
                }
            );


        if (!result) {
            return;
        }


        if (
            !result.ok &&
            !result.success
        ) {
            if (feedback) {
                feedback.textContent =
                    result.error ||
                    result.message ||
                    result.detail ||
                    "Pickup QR verification failed.";
                feedback.className = "form-feedback error";
            }
            return;
        }

        if (feedback) {
            feedback.textContent = "Pickup QR verified. Delivery is marked as picked up.";
            feedback.className = "form-feedback success";
        }
        qrInput.value = "";
        await loadMyDeliveries();


    } catch (error) {

        console.error(
            "Pickup error:",
            error
        );

        if (feedback) {
            feedback.textContent = "Could not reach the service. Check that the backend is running.";
            feedback.className = "form-feedback error";
        }
    } finally {
        restoreButton();
    }
}


/* =========================================================
   START DELIVERY
   ========================================================= */

async function startDelivery(
    deliveryId,
    button
) {

    if (!requireRole("volunteer")) {
        return;
    }


    const restoreButton = setButtonPending(button, "Starting…");
    try {

        const result =
            await apiRequest(
                "/volunteer/delivery/" +
                deliveryId +
                "/start",
                {
                    method: "POST",
                    body: JSON.stringify({})
                }
            );


        if (!result) {
            return;
        }


        if (
            !result.ok &&
            !result.success
        ) {

            alert(
                "❌ " +
                (
                    result.error ||
                    result.message ||
                    result.detail ||
                    "Could not start delivery."
                )
            );

            return;
        }


        alert(
            "🚚 Delivery started!"
        );


        await loadMyDeliveries();


    } catch (error) {

        console.error(
            "Start delivery error:",
            error
        );

        alert(
            "❌ Could not connect to backend."
        );
    } finally {
        restoreButton();
    }
}


/* =========================================================
   COMPLETE DELIVERY
   ========================================================= */

async function completeDelivery(
    deliveryId,
    button
) {

    if (!requireRole("volunteer")) {
        return;
    }


    const restoreButton = setButtonPending(button, "Completing…");
    try {

        const result =
            await apiRequest(
                "/volunteer/delivery/" +
                deliveryId +
                "/complete",
                {
                    method: "POST",
                    body: JSON.stringify({})
                }
            );


        if (!result) {
            return;
        }


        if (
            !result.ok &&
            !result.success
        ) {

            alert(
                "❌ " +
                (
                    result.error ||
                    result.message ||
                    result.detail ||
                    "Could not complete delivery."
                )
            );

            return;
        }


        alert(
            "✅ Delivery completed successfully!"
        );


        await loadMyDeliveries();


    } catch (error) {

        console.error(
            "Complete delivery error:",
            error
        );

        alert(
            "❌ Could not connect to backend."
        );
    } finally {
        restoreButton();
    }
}


/* =========================================================
   VOLUNTEER PROFILE LOAD
   ========================================================= */

async function loadVolunteerProfile() {

    if (!requireRole("volunteer")) {
        return;
    }


    try {

        const result =
            await apiRequest(
                "/volunteer/profile",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }


        const profile =
            result.profile ||
            result.data ||
            result;


        const vehicleElement =
            document.getElementById(
                "vehicleType"
            );

        const phoneElement =
            document.getElementById(
                "volunteerPhone"
            );

        const cityElement =
            document.getElementById(
                "volunteerCity"
            );
        const latitudeElement =
            document.getElementById("volunteerLatitude");
        const longitudeElement =
            document.getElementById("volunteerLongitude");
        const profileForm =
            document.getElementById("volunteerProfileForm");
        const messageElement =
            document.getElementById("volunteerProfileMessage");

        if (!result.success) {
            if (result.status === 404 && profileForm) {
                profileForm.dataset.profileExists = "false";
                if (messageElement) {
                    messageElement.textContent =
                        "Add your volunteer details to get started.";
                    messageElement.className = "form-feedback pending";
                }
            } else if (messageElement) {
                messageElement.textContent =
                    result.error || "Could not load your volunteer profile.";
                messageElement.className = "form-feedback error";
            }
            return;
        }

        if (profileForm) {
            profileForm.dataset.profileExists = "true";
        }

        if (
            vehicleElement &&
            profile.vehicle_type
        ) {

            vehicleElement.value =
                profile.vehicle_type;
        }


        if (
            phoneElement &&
            profile.phone
        ) {

            phoneElement.value =
                profile.phone;
        }


        if (
            cityElement &&
            profile.city
        ) {

            cityElement.value =
                profile.city;
        }

        if (latitudeElement && profile.latitude !== null && profile.latitude !== undefined) {
            latitudeElement.value = profile.latitude;
        }

        if (longitudeElement && profile.longitude !== null && profile.longitude !== undefined) {
            longitudeElement.value = profile.longitude;
        }

    } catch (error) {

        console.error(
            "Volunteer profile load error:",
            error
        );
        const messageElement =
            document.getElementById("volunteerProfileMessage");
        if (messageElement) {
            messageElement.textContent =
                "Could not reach the service. Check that the backend is running.";
            messageElement.className = "form-feedback error";
        }
    }
}


/* =========================================================
   NOTIFICATIONS
   ========================================================= */

async function loadNotifications() {

    if (!requireLogin()) {
        return;
    }

    const container = document.getElementById("notificationList");
    if (container) {
        container.textContent = "Loading notifications…";
    }
    setNotificationFeedback("");

    try {

        const result =
            await apiRequest(
                "/notifications",
                {
                    method: "GET"
                }
            );

        if (!result) {
            showNotificationLoadError(
                "Notifications could not be loaded. Please try again."
            );
            return;
        }

        if (!result.success || !result.ok || !Array.isArray(result.data)) {
            showNotificationLoadError(
                result.error || "The notification service returned an invalid response."
            );
            return;
        }

        displayNotifications(
            result.data
        );


    } catch (error) {

        console.error(
            "Notification error:",
            error
        );
        showNotificationLoadError(
            "Could not connect to the notification service. Check your connection and try again."
        );
    }
}


function setNotificationFeedback(message, isError = false) {
    const feedback = document.getElementById("notificationFeedback");
    if (!feedback) {
        return;
    }

    feedback.textContent = message;
    feedback.className = isError
        ? "form-feedback error"
        : "form-feedback";
}


function showNotificationLoadError(message) {
    const container = document.getElementById("notificationList");
    if (container) {
        container.textContent = "Notifications are unavailable.";
    }
    setNotificationFeedback(message, true);
}


/* =========================================================
   DISPLAY NOTIFICATIONS
   ========================================================= */

function displayNotifications(
    notifications
) {

    const container =
        document.getElementById(
            "notificationList"
        );


    if (!container) {
        return;
    }


    container.innerHTML = "";

    if (!Array.isArray(notifications)) {
        container.textContent = "Notifications are unavailable.";
        setNotificationFeedback(
            "The notification service returned an invalid response.",
            true
        );
        return;
    }

    const unreadCount = notifications.filter(
        function (notification) {
            return !notification.is_read;
        }
    ).length;
    const countElement = document.getElementById("notificationCount");
    if (countElement) {
        countElement.textContent = String(unreadCount);
    }

    if (
        notifications.length === 0
    ) {

        const emptyState = document.createElement("p");
        emptyState.className = "notification-empty";
        emptyState.textContent = "No notifications yet.";
        container.appendChild(emptyState);

        return;
    }


    notifications.forEach(
        function (notification) {

            const item =
                document.createElement(
                    "div"
                );


            item.className =
                notification.is_read
                    ? "notification-record read"
                    : "notification-record unread";

            const message = document.createElement("p");
            message.textContent = notification.message || "Notification";
            item.appendChild(message);

            const createdAt = document.createElement("small");
            createdAt.textContent = formatDate(notification.created_at);
            item.appendChild(createdAt);

            if (!notification.is_read) {
                const markReadButton = document.createElement("button");
                markReadButton.type = "button";
                markReadButton.textContent = "Mark as read";
                markReadButton.addEventListener("click", function () {
                    markNotificationRead(notification.id);
                });
                item.appendChild(markReadButton);
            }


            container.appendChild(
                item
            );
        }
    );
}


/* =========================================================
   MARK NOTIFICATION READ
   ========================================================= */

async function markNotificationRead(
    notificationId
) {

    if (!requireLogin()) {
        return;
    }

    setNotificationFeedback("");

    try {

        const result =
            await apiRequest(
                "/notifications/" +
                notificationId +
                "/read",
                {
                    method: "PUT",
                    body: JSON.stringify({})
                }
            );


        if (!result) {
            setNotificationFeedback(
                "Could not update this notification. Please try again.",
                true
            );
            return;
        }

        if (!result.success || !result.ok) {
            setNotificationFeedback(
                result.error || "Could not update this notification.",
                true
            );
            return;
        }

        await loadNotifications();


    } catch (error) {

        console.error(
            "Notification read error:",
            error
        );
        setNotificationFeedback(
            "Could not connect to the notification service. Please try again.",
            true
        );
    }
}


/* =========================================================
   DONOR ANALYTICS
   ========================================================= */

async function loadDonorAnalytics() {

    if (!requireLogin()) {
        return;
    }


    try {

        const result =
            await apiRequest(
                "/analytics/donor",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }


        console.log(
            "Donor analytics:",
            result
        );


    } catch (error) {

        console.error(
            "Donor analytics error:",
            error
        );
    }
}


/* =========================================================
   NGO ANALYTICS
   ========================================================= */

async function loadNGOAnalytics() {

    if (!requireLogin()) {
        return;
    }


    try {

        const result =
            await apiRequest(
                "/analytics/ngo",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }


        console.log(
            "NGO analytics:",
            result
        );


    } catch (error) {

        console.error(
            "NGO analytics error:",
            error
        );
    }
}


/* =========================================================
   ADMIN ANALYTICS
   ========================================================= */

async function loadAdminAnalytics() {
    if (!requireRole("admin")) {
        return;
    }

    try {
        const message = document.getElementById("adminAnalyticsMessage");
        const result = await apiRequest("/analytics/admin", { method: "GET" });
        if (!result || !result.success || !result.data) {
            if (message) {
                message.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not load analytics.";
                message.className = "form-feedback error";
            }
            return;
        }

        Object.keys(result.data).forEach(function (key) {
            const element = document.getElementById("adminAnalytics_" + key);
            if (element) {
                element.textContent = String(result.data[key] ?? 0);
            }
        });
        if (message) {
            message.textContent = "";
        }
        await loadAdminRecentDonations("adminAnalyticsDonationsTable", true);
    } catch (error) {
        console.error("Admin analytics error:", error);
        const message = document.getElementById("adminAnalyticsMessage");
        if (message) {
            message.textContent = "Could not reach the service. Check that the backend is running.";
            message.className = "form-feedback error";
        }
    }
}

function renderAdminTable(tableId, rows, columns) {
    const table = document.getElementById(tableId);
    const body = table && table.querySelector("tbody");
    if (!body) {
        return;
    }
    body.replaceChildren();

    if (!Array.isArray(rows) || rows.length === 0) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = columns.length;
        cell.textContent = "No records found.";
        row.appendChild(cell);
        body.appendChild(row);
        return;
    }

    rows.forEach(function (record) {
        const row = document.createElement("tr");
        columns.forEach(function (column) {
            const cell = document.createElement("td");
            const value = record[column[0]];
            cell.textContent = value === null || value === undefined || value === ""
                ? "—"
                : String(value);
            row.appendChild(cell);
        });
        body.appendChild(row);
    });
}

async function loadAdminTable(endpoint, tableId, columns, label) {
    if (!requireRole("admin")) {
        return;
    }

    const table = document.getElementById(tableId);
    const body = table && table.querySelector("tbody");
    if (body) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = columns.length;
        cell.textContent = "Loading " + label + "…";
        row.appendChild(cell);
        body.replaceChildren(row);
    }

    try {
        const result = await apiRequest(endpoint, { method: "GET" });
        if (!result || !result.success || !Array.isArray(result.data)) {
            renderAdminTable(tableId, [], columns);
            const cell = body && body.querySelector("td");
            if (cell) {
                cell.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not load " + label + ".";
            }
            return;
        }
        renderAdminTable(tableId, result.data, columns);
    } catch (error) {
        console.error("Admin " + label + " error:", error);
        renderAdminTable(tableId, [], columns);
        const cell = body && body.querySelector("td");
        if (cell) {
            cell.textContent = "Could not reach the service. Check that the backend is running.";
        }
    }
}


/* =========================================================
   ADMIN USERS
   ========================================================= */

async function loadAdminUsers() {
    return loadAdminTable("/admin/users", "adminUsersTable", [
        ["name", "Name"], ["email", "Email"], ["role", "Role"],
        ["phone", "Phone"], ["city", "City"], ["is_active", "Active"]
    ], "users");
}


/* =========================================================
   ADMIN NGOS
   ========================================================= */

async function loadAdminNGOs() {
    if (!requireRole("admin")) {
        return;
    }

    const table = document.getElementById("adminNGOsTable");
    const body = table && table.querySelector("tbody");
    const message = document.getElementById("adminNGOsMessage");
    const columnsCount = 6;

    if (message) {
        message.textContent = "";
        message.className = "form-feedback";
    }
    if (body) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = columnsCount;
        cell.textContent = "Loading NGOs…";
        row.appendChild(cell);
        body.replaceChildren(row);
    }

    try {
        const result = await apiRequest("/admin/ngos", { method: "GET" });
        if (!result || !result.success || !Array.isArray(result.data)) {
            renderAdminNGORows([]);
            const cell = body && body.querySelector("td");
            if (cell) {
                cell.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not load NGOs.";
            }
            return;
        }
        renderAdminNGORows(result.data);
    } catch (error) {
        console.error("Admin NGOs error:", error);
        renderAdminNGORows([]);
        const cell = body && body.querySelector("td");
        if (cell) {
            cell.textContent = "Could not reach the service. Check that the backend is running.";
        }
    }
}

function renderAdminNGORows(ngos) {
    const table = document.getElementById("adminNGOsTable");
    const body = table && table.querySelector("tbody");
    if (!body) {
        return;
    }

    body.replaceChildren();
    if (!Array.isArray(ngos) || ngos.length === 0) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = 6;
        cell.textContent = "No NGOs found.";
        row.appendChild(cell);
        body.appendChild(row);
        return;
    }

    ngos.forEach(function (ngo) {
        const row = document.createElement("tr");
        [
            ngo.organization_name,
            ngo.registration_number,
            ngo.city,
            ngo.capacity,
            ngo.verified ? "Verified" : "Pending"
        ].forEach(function (value) {
            const cell = document.createElement("td");
            cell.textContent = value === null || value === undefined || value === ""
                ? "—"
                : String(value);
            row.appendChild(cell);
        });

        const actionCell = document.createElement("td");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "accept-button";
        button.textContent = ngo.verified ? "Verified" : "Verify NGO";
        button.disabled = Boolean(ngo.verified);
        if (!ngo.verified) {
            button.addEventListener("click", function () {
                verifyAdminNGO(ngo.id, button);
            });
        }
        actionCell.appendChild(button);
        row.appendChild(actionCell);
        body.appendChild(row);
    });
}

async function verifyAdminNGO(ngoId, button) {
    if (!requireRole("admin")) {
        return;
    }

    const message = document.getElementById("adminNGOsMessage");
    const restoreButton = setButtonPending(button, "Verifying…");
    if (message) {
        message.textContent = "Verifying NGO…";
        message.className = "form-feedback pending";
    }

    try {
        const result = await apiRequest("/admin/ngo/" + encodeURIComponent(ngoId) + "/verify", {
            method: "PUT"
        });
        if (!result || !result.success) {
            if (message) {
                message.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not verify NGO.";
                message.className = "form-feedback error";
            }
            restoreButton();
            return;
        }
        await loadAdminNGOs();
        if (message) {
            message.textContent = "NGO verified.";
            message.className = "form-feedback success";
        }
    } catch (error) {
        console.error("Admin NGO verification error:", error);
        if (message) {
            message.textContent = "Could not reach the service. Check that the backend is running.";
            message.className = "form-feedback error";
        }
        restoreButton();
    }
}


/* =========================================================
   ADMIN DONATIONS
   ========================================================= */

async function loadAdminDonations() {
    return loadAdminTable("/admin/donations", "adminDonationsTable", [
        ["food_name", "Food"], ["quantity", "Quantity"], ["unit", "Unit"],
        ["pickup_location", "Location"], ["status", "Status"], ["priority", "Priority"]
    ], "donations");
}


/* =========================================================
   ADMIN DELIVERIES
   ========================================================= */

async function loadAdminDeliveries() {
    return loadAdminTable("/admin/deliveries", "adminDeliveriesTable", [
        ["id", "ID"], ["donation_id", "Donation"], ["status", "Status"],
        ["pickup_location", "Pickup"], ["delivery_location", "Destination"]
    ], "deliveries");
}


/* =========================================================
   ADMIN STATISTICS
   ========================================================= */

async function loadAdminStats() {
    if (!requireRole("admin")) {
        return;
    }

    const message = document.getElementById("adminStatsMessage");
    try {
        const result = await apiRequest("/admin/stats", { method: "GET" });
        if (!result || !result.success || !result.data) {
            if (message) {
                message.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not load dashboard statistics.";
                message.className = "form-feedback error";
            }
            setAdminStatsUnavailable();
            return;
        }

        const stats = result.data;
        const cardValues = {
            adminUsersTotal: stats.users ?? 0,
            adminDonationsTotal: stats.pending_donations ?? 0,
            adminDeliveriesTotal: stats.deliveries ?? 0,
            adminCompletedDonations: stats.completed_donations ?? 0
        };
        Object.keys(cardValues).forEach(function (id) {
            const element = document.getElementById(id);
            if (element) {
                element.textContent = String(cardValues[id]);
            }
        });
        Object.keys(stats).forEach(function (key) {
            const element = document.getElementById("adminStat_" + key);
            if (element) {
                element.textContent = String(stats[key]);
            }
        });
        renderAdminTable("adminSummaryTable", [
            { module: "Users", value: stats.users },
            { module: "Donations", value: stats.donations },
            { module: "Deliveries", value: stats.deliveries },
            { module: "Completed donations", value: stats.completed_donations }
        ], [["module", "Module"], ["value", "Records"]]);
        if (message) {
            message.textContent = "";
            message.className = "form-feedback";
        }
    } catch (error) {
        console.error("Admin stats error:", error);
        if (message) {
            message.textContent = "Could not reach the service. Check that the backend is running.";
            message.className = "form-feedback error";
        }
        setAdminStatsUnavailable();
    }
}

function setAdminStatsUnavailable() {
    [
        "adminUsersTotal",
        "adminDonationsTotal",
        "adminDeliveriesTotal",
        "adminCompletedDonations"
    ].forEach(function (id) {
        const element = document.getElementById(id);
        if (element) {
            element.textContent = "—";
        }
    });
    renderAdminTable("adminSummaryTable", [], [
        ["module", "Module"],
        ["value", "Records"]
    ]);
    const table = document.getElementById("adminSummaryTable");
    const cell = table && table.querySelector("tbody td");
    if (cell) {
        cell.textContent = "Statistics unavailable.";
    }
}

async function loadAdminRecentDonations(tableId, includeCreatedAt) {
    if (!requireRole("admin")) {
        return;
    }

    const columns = [
        ["food_name", "Food"], ["quantity", "Quantity"], ["pickup_location", "Location"],
        ["status", "Status"]
    ];
    columns.push(includeCreatedAt ? ["created_at", "Created"] : ["priority", "Priority"]);
    const table = document.getElementById(tableId);
    const body = table && table.querySelector("tbody");

    try {
        const result = await apiRequest("/admin/donations", {
            method: "GET",
            cache: "no-store"
        });
        if (!result || !result.success || !Array.isArray(result.data)) {
            renderAdminTable(tableId, [], columns);
            const cell = body && body.querySelector("td");
            if (cell) {
                cell.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not load donations.";
            }
            return;
        }
        const newestFirst = result.data.slice().sort(function (first, second) {
            const firstCreated = Date.parse(first.created_at || "");
            const secondCreated = Date.parse(second.created_at || "");
            if (
                Number.isFinite(firstCreated) &&
                Number.isFinite(secondCreated) &&
                firstCreated !== secondCreated
            ) {
                return secondCreated - firstCreated;
            }

            const idDifference = Number(second.id) - Number(first.id);
            return Number.isFinite(idDifference) ? idDifference : 0;
        });
        renderAdminTable(tableId, newestFirst.slice(0, 10), columns);
    } catch (error) {
        console.error("Admin recent donations error:", error);
        renderAdminTable(tableId, [], columns);
        const cell = body && body.querySelector("td");
        if (cell) {
            cell.textContent = "Could not reach the service. Check that the backend is running.";
        }
    }
}

async function loadAdminProfile() {
    if (!requireRole("admin")) {
        return;
    }

    const details = document.getElementById("adminProfileDetails");
    const message = document.getElementById("adminProfileMessage");
    try {
        const result = await apiRequest("/auth/me", { method: "GET" });
        const user = result && (result.data || result.user);
        if (!result || !result.success || !user) {
            if (message) {
                message.textContent = result && (result.error || result.message)
                    ? result.error || result.message
                    : "Could not load administrator details.";
                message.className = "form-feedback error";
            }
            return;
        }
        if (details) {
            details.replaceChildren();
            [["Name", user.name], ["Email", user.email], ["Role", user.role]].forEach(function (entry) {
                const paragraph = document.createElement("p");
                const label = document.createElement("strong");
                label.textContent = entry[0] + ": ";
                paragraph.append(label, document.createTextNode(entry[1] || "—"));
                details.appendChild(paragraph);
            });
        }
        if (message) {
            message.textContent = "";
        }
    } catch (error) {
        console.error("Admin profile error:", error);
        if (message) {
            message.textContent = "Could not reach the service. Check that the backend is running.";
            message.className = "form-feedback error";
        }
    }
}


/* =========================================================
   NGO PROFILE
   ========================================================= */

let ngoProfileExists = false;
const ngoProfileForm = document.getElementById("ngoProfileForm");
const ngoLocationSearchButton =
    document.getElementById("ngoAddressSearchButton");

if (ngoProfileForm) {
    const latitudeField = document.getElementById("ngoLatitude");
    const longitudeField = document.getElementById("ngoLongitude");
    const locationMessage = document.getElementById("ngoLocationMessage");
    const coordinatesSummary =
        document.getElementById("ngoCoordinatesSummary");
    const resultsList =
        document.getElementById("ngoAddressSearchResults");
    const profileSubmitButton =
        ngoProfileForm.querySelector('button[type="submit"]');
    let locationSearchController = null;

    function setNGOLocationMessage(text, isError) {
        locationMessage.textContent = text;
        locationMessage.className =
            isError ? "form-feedback error" : "form-feedback pending";
    }

    function hasNGOCoordinates() {
        const latitude = Number(latitudeField.value);
        const longitude = Number(longitudeField.value);
        return Boolean(latitudeField.value && longitudeField.value) &&
            Number.isFinite(latitude) &&
            Number.isFinite(longitude) &&
            latitude >= -90 && latitude <= 90 &&
            longitude >= -180 && longitude <= 180;
    }

    function clearNGOCoordinates(message) {
        latitudeField.value = "";
        longitudeField.value = "";
        coordinatesSummary.textContent = "";
        resultsList.innerHTML = "";
        profileSubmitButton.disabled = true;
        if (message) {
            setNGOLocationMessage(message, false);
        }
    }

    [
        "ngoAddress",
        "ngoCity",
        "ngoPincode"
    ].forEach(function (id) {
        document.getElementById(id).addEventListener("input", function () {
            if (locationSearchController) {
                locationSearchController.abort();
            }
            clearNGOCoordinates(
                "The organization address changed. Search again to calculate new coordinates."
            );
        });
    });

    ngoLocationSearchButton.addEventListener("click", async function () {
        const address = document.getElementById("ngoAddress").value.trim();
        const query = [
            address,
            document.getElementById("ngoCity").value.trim(),
            document.getElementById("ngoPincode").value.trim()
        ].filter(Boolean).join(", ");

        if (!address) {
            setNGOLocationMessage(
                "Enter the organization address before searching.",
                true
            );
            return;
        }

        if (locationSearchController) {
            locationSearchController.abort();
        }
        locationSearchController = new AbortController();
        const controller = locationSearchController;
        resultsList.innerHTML = "";
        clearNGOCoordinates("");
        ngoLocationSearchButton.disabled = true;
        ngoLocationSearchButton.textContent = "Searching…";
        setNGOLocationMessage("Searching Photon for matching addresses…", false);

        try {
            const features = await searchPhotonLocationWithFallback(
                query,
                controller.signal
            );
            const validFeatures = features.filter(function (feature) {
                const coordinates = feature.geometry?.coordinates;
                return Array.isArray(coordinates) &&
                    Number.isFinite(Number(coordinates[0])) &&
                    Number.isFinite(Number(coordinates[1])) &&
                    Number(coordinates[0]) >= -180 &&
                    Number(coordinates[0]) <= 180 &&
                    Number(coordinates[1]) >= -90 &&
                    Number(coordinates[1]) <= 90;
            });

            if (!validFeatures.length) {
                setNGOLocationMessage(
                    "No address results found. Try a simpler address without extra notes or the postal code.",
                    true
                );
                return;
            }

            validFeatures.forEach(function (feature) {
                const coordinates = feature.geometry.coordinates;
                const resultItem = document.createElement("li");
                const resultButton = document.createElement("button");
                const label =
                    photonLocationLabel(feature) || "Unnamed location";
                resultButton.type = "button";
                resultButton.textContent = label;
                resultButton.addEventListener("click", function () {
                    const longitude = Number(coordinates[0]);
                    const latitude = Number(coordinates[1]);
                    longitudeField.value = String(longitude);
                    latitudeField.value = String(latitude);
                    coordinatesSummary.textContent =
                        `Selected coordinates: ${latitude.toFixed(6)}, ${longitude.toFixed(6)}`;
                    profileSubmitButton.disabled = false;
                    setNGOLocationMessage(
                        "Address selected. Save organization details to use these coordinates.",
                        false
                    );
                });
                resultItem.appendChild(resultButton);
                resultsList.appendChild(resultItem);
            });

            setNGOLocationMessage(
                "Choose the result that matches the organization location.",
                false
            );
        } catch (error) {
            if (error.name !== "AbortError") {
                console.error("NGO address search failed:", error);
                setNGOLocationMessage(
                    "Address search failed. Check your connection and try again.",
                    true
                );
            }
        } finally {
            if (locationSearchController === controller) {
                locationSearchController = null;
                ngoLocationSearchButton.disabled = false;
                ngoLocationSearchButton.textContent = "Search address";
            }
        }
    });

    ngoProfileForm.addEventListener("submit", async function (event) {
        event.preventDefault();

        if (!requireRole("ngo") || !ngoProfileForm.reportValidity()) {
            return;
        }

        const message = document.getElementById("ngoProfileMessage");
        const latitudeValue = latitudeField.value;
        const longitudeValue = longitudeField.value;

        if (!hasNGOCoordinates()) {
            message.textContent =
                "Search for and select the organization address before saving.";
            message.className = "form-feedback error";
            return;
        }

        const payload = {
            organization_name: document.getElementById("ngoOrganizationName").value.trim(),
            registration_number: document.getElementById("ngoRegistrationNumber").value.trim(),
            address: document.getElementById("ngoAddress").value.trim(),
            city: document.getElementById("ngoCity").value.trim(),
            pincode: document.getElementById("ngoPincode").value.trim(),
            food_types_required: document.getElementById("ngoFoodTypes").value.trim(),
            capacity: Number(document.getElementById("ngoCapacity").value || "0"),
            latitude: Number(latitudeValue),
            longitude: Number(longitudeValue),
            description: document.getElementById("ngoDescription").value.trim()
        };

        if (
            !Number.isInteger(payload.capacity) ||
            payload.capacity < 0 ||
            payload.latitude < -90 || payload.latitude > 90 ||
            payload.longitude < -180 || payload.longitude > 180
        ) {
            message.textContent = "Check the capacity and selected organization location.";
            message.className = "form-feedback error";
            return;
        }

        const submitButton =
            ngoProfileForm.querySelector('button[type="submit"]');
        const restoreButton =
            setButtonPending(submitButton, "Saving details…");
        message.textContent = "Saving organization details…";
        message.className = "form-feedback pending";

        try {
            const result = await apiRequest("/ngo/profile", {
                method: ngoProfileExists ? "PUT" : "POST",
                body: JSON.stringify(payload)
            });

            if (!result || !result.success) {
                message.textContent = result?.error || "Could not save the organization profile.";
                message.className = "form-feedback error";
                return;
            }

            ngoProfileExists = true;
            message.textContent = "Organization details saved.";
            message.className = "form-feedback success";
            await Promise.all([
                loadNGOAvailableFood(),
                loadNGODeliveryRoute()
            ]);
        } catch (error) {
            console.error("NGO profile save failed:", error);
            message.textContent = "Could not reach the service. Check that the backend is running.";
            message.className = "form-feedback error";
        } finally {
            restoreButton();
        }
    });
}

async function loadNGOProfile() {

    if (!requireRole("ngo")) {
        return;
    }


    try {

        const result =
            await apiRequest(
                "/ngo/profile",
                {
                    method: "GET"
                }
            );


        if (!result) {
            return;
        }


        if (!result.success || !result.data) {
            const message = document.getElementById("ngoProfileMessage");
            const displayName = document.getElementById("ngoDisplayName");
            const verificationStatus =
                document.getElementById("ngoVerificationStatus");
            const user = getLoggedInUser();
            if (displayName && user) {
                displayName.textContent = user.name || "Your organization";
            }
            if (verificationStatus) {
                verificationStatus.textContent =
                    result.status === 404 ? "Profile setup required" : "Organization account";
            }
            if (message && result.status === 404) {
                message.textContent = "Add your organization details to enable delivery routing.";
                message.className = "form-feedback pending";
            }
            return;
        }

        ngoProfileExists = true;
        const profile = result.data;
        const displayName = document.getElementById("ngoDisplayName");
        if (displayName) {
            displayName.textContent =
                profile.organization_name ||
                getLoggedInUser()?.name ||
                "Your organization";
        }
        const verificationStatus =
            document.getElementById("ngoVerificationStatus");
        if (verificationStatus) {
            verificationStatus.textContent =
                profile.verified ? "Verified organization" : "Verification pending";
        }
        const values = {
            ngoOrganizationName: profile.organization_name,
            ngoRegistrationNumber: profile.registration_number,
            ngoAddress: profile.address,
            ngoCity: profile.city,
            ngoPincode: profile.pincode,
            ngoFoodTypes: profile.food_types_required,
            ngoCapacity: profile.capacity,
            ngoLatitude: profile.latitude,
            ngoLongitude: profile.longitude,
            ngoDescription: profile.description
        };

        Object.entries(values).forEach(function ([id, value]) {
            const field = document.getElementById(id);
            if (field && value !== null && value !== undefined) {
                field.value = value;
            }
        });

        if (hasNGOCoordinates()) {
            coordinatesSummary.textContent =
                `Saved coordinates: ${Number(latitudeField.value).toFixed(6)}, ${Number(longitudeField.value).toFixed(6)}`;
            profileSubmitButton.disabled = false;
            setNGOLocationMessage(
                "Saved organization coordinates are loaded. Search again if the address changes.",
                false
            );
        } else {
            clearNGOCoordinates(
                "Search for and select the organization address to calculate coordinates."
            );
        }

    } catch (error) {

        console.error(
            "NGO profile error:",
            error
        );
    }
}


/* =========================================================
   NGO PAGE SEARCH
   ========================================================= */

function filterAvailableFood() {

    const searchInput =
        document.getElementById(
            "foodSearch"
        );

    const typeFilter =
        document.getElementById(
            "foodTypeFilter"
        );

    const rows =
        document.querySelectorAll(
            "#availableFoodList tr"
        );


    if (!searchInput) {
        return;
    }


    const search =
        searchInput.value
            .toLowerCase()
            .trim();


    const type =
        typeFilter
            ? typeFilter.value
                .toLowerCase()
                .trim()
            : "";


    rows.forEach(
        function (row) {

            const text =
                row.textContent
                    .toLowerCase();


            const matchesSearch =
                text.includes(search);


            const matchesType =
                !type ||
                text.includes(type);


            row.style.display =
                matchesSearch &&
                matchesType
                    ? ""
                    : "none";
        }
    );
}


/* =========================================================
   NEED FOOD SEARCH
   ========================================================= */

function filterNeedFood() {

    const searchElement =
        document.getElementById(
            "needFoodSearch"
        );

    const typeElement =
        document.getElementById(
            "needFoodType"
        );

    const cards =
        document.querySelectorAll(
            "#needFoodList .available-food-card"
        );


    if (!searchElement) {
        return;
    }


    const search =
        searchElement.value
            .toLowerCase()
            .trim();


    const type =
        typeElement
            ? typeElement.value
                .toLowerCase()
                .trim()
            : "";


    cards.forEach(
        function (card) {

            const text =
                card.textContent
                    .toLowerCase();


            const matchesSearch =
                text.includes(search);


            const matchesType =
                !type ||
                text.includes(type);


            card.style.display =
                matchesSearch &&
                matchesType
                    ? ""
                    : "none";
        }
    );
}


/* =========================================================
   PAGE INITIALIZATION
   ========================================================= */

document.addEventListener(
    "DOMContentLoaded",
    function () {

        const routeSelector = document.getElementById("deliverySelector");
        if (routeSelector) {
            routeSelector.addEventListener("change", function () {
                updateDeliveryRouteSelectionSummary();
                optimizeSelectedDeliveryRoute();
            });
            updateDeliveryRouteSelectionSummary();
        }

        const page =
            window.location.pathname
                .split("/")
                .pop()
                .toLowerCase();


        /* -------------------------
           LOGIN PAGE
           ------------------------- */

        if (
            page === "login.html"
        ) {

            /*
             * Do NOT automatically show
             * session expired here.
             *
             * User can simply login again.
             */

            return;
        }


        /* -------------------------
           REGISTER PAGE
           ------------------------- */

        if (
            page === "register.html"
        ) {

            return;
        }


        /* -------------------------
           DONOR DASHBOARD
           ------------------------- */

        if (
            page === "dashboard.html"
        ) {

            if (!requireRole("donor")) {
                return;
            }

            loadDonorDashboard();

            loadNotifications();

            return;
        }

        if (page === "notifications.html") {
            if (!requireRole("donor")) {
                return;
            }
            loadNotifications();
            return;
        }


        /* -------------------------
           DONATE PAGE
           ------------------------- */

        if (
            page === "donate.html"
        ) {

            requireRole("donor");

            return;
        }


        /* -------------------------
           NGO DASHBOARD
           ------------------------- */

        if (
            page === "ngo_dashboard.html" ||
            page === "ngo-dashboard.html"
        ) {

            if (!requireRole("ngo")) {
                return;
            }

            loadNGOAvailableFood();

            loadNGOClaims();

            loadNGOFoodRequests();

            loadNGOProfile();

            loadNotifications();

            loadNGODeliveryRoute();

            return;
        }

        if (page === "ngo-notifications.html") {
            if (!requireRole("ngo")) {
                return;
            }
            loadNotifications();
            return;
        }


        /* -------------------------
           NEED FOOD
           ------------------------- */

        if (
            page === "need_food.html" ||
            page === "need-food.html"
        ) {

            if (!requireRole("ngo")) {
                return;
            }

            loadNeedFood();

            return;
        }


        /* -------------------------
           VOLUNTEER
           ------------------------- */

        if (
            page === "volunteer.html"
        ) {

            if (!requireRole("volunteer")) {
                return;
            }

            const user = getLoggedInUser();
            const displayName =
                document.getElementById("volunteerDisplayName");
            if (displayName && user) {
                displayName.textContent =
                    user.name || user.email || "Community volunteer";
            }

            loadVolunteerProfile();

            loadAvailableDeliveries();

            loadMyDeliveries();

            loadNotifications();

            return;
        }


        /* -------------------------
           ADMIN
           ------------------------- */

        if (
            page === "admin.html"
        ) {
            loadAdminStats();
            loadAdminRecentDonations("adminRecentDonationsTable", false);
            return;
        }

        if (page === "admin-users.html") {
            loadAdminUsers();
            return;
        }

        if (page === "admin-ngos.html") {
            loadAdminNGOs();
            return;
        }

        if (page === "admin-donations.html") {
            loadAdminDonations();
            return;
        }

        if (page === "admin-deliveries.html") {
            loadAdminDeliveries();
            return;
        }

        if (page === "admin-analytics.html") {
            loadAdminAnalytics();
            return;
        }

        if (page === "admin-profile.html") {
            loadAdminProfile();
            return;
        }

        if (page === "admin-notifications.html") {
            if (!requireRole("admin")) {
                return;
            }
            loadNotifications();
            return;
        }

    }
);


/* =========================================================
   BACKWARD COMPATIBILITY FUNCTIONS
   =========================================================

   These prevent older HTML onclick handlers
   from causing "function not defined" errors.
   ========================================================= */

function displayDonations() {
    loadDonorDashboard();
}


function displayAvailableFood() {
    loadNGOAvailableFood();
}


function displayNGORequests() {
    loadNGOClaims();
}


function displayPickups() {
    loadNGOClaims();
}


function updateDonorStatistics() {
    loadDonorDashboard();
}


function updateNGOStatistics() {
    loadNGOClaims();
}


function displayNeedFood() {
    loadNeedFood();
}

// ==========================================
// ROUTE OPTIMIZATION MAP
// ==========================================

let routeMapInstance = null;
let routeMapLayers = [];
let routeMapRequestId = 0;
let routeMapTileError = false;
let routeButtonState = null;
let ngoRouteDeliveries = [];

function restoreRouteButton() {
    if (!routeButtonState) {
        return;
    }

    const button = document.getElementById("optimizeDeliveryRouteButton");
    if (button) {
        button.innerHTML = routeButtonState.html;
        button.disabled = routeButtonState.disabled;
    }
    routeButtonState = null;
}

function clearDeliveryRoute(message) {
    routeMapRequestId += 1;
    restoreRouteButton();
    if (routeMapInstance) {
        routeMapLayers.forEach(function (layer) {
            routeMapInstance.removeLayer(layer);
        });
        routeMapLayers = [];
    }
    const distanceElement = document.getElementById("routeDistance");
    const timeElement = document.getElementById("routeTime");
    const statusElement = document.getElementById("routeStatus");
    const stopList = document.getElementById("routeStopOrder");
    if (distanceElement) {
        distanceElement.textContent = "—";
    }
    if (timeElement) {
        timeElement.textContent = "—";
    }
    if (statusElement) {
        statusElement.textContent = message;
    }
    if (stopList) {
        stopList.replaceChildren();
    }
}

function displayRouteStopOrder(routeData) {
    const stopList = document.getElementById("routeStopOrder");
    if (!stopList) {
        return;
    }

    stopList.replaceChildren();
    if (routeData.starts_at_destination) {
        const origin = document.createElement("li");
        origin.textContent =
            `Start at: ${routeData.destination.organization_name} — ${routeData.destination.location}`;
        stopList.appendChild(origin);
    }
    routeData.ordered_stops.forEach(function (stop) {
        const item = document.createElement("li");
        item.value = stop.route_order;
        item.textContent =
            `Delivery #${stop.delivery_id} — ${stop.food_name} — ${stop.pickup_location}`;
        stopList.appendChild(item);
    });
    const destination = document.createElement("li");
    destination.textContent =
        `Final destination: ${routeData.destination.organization_name} — ${routeData.destination.location}`;
    stopList.appendChild(destination);
}

async function renderOptimizedDeliveryRoute(routeData, requestId) {
    const mapElement = document.getElementById("routeMap");
    const statusElement = document.getElementById("routeStatus");
    const distanceElement = document.getElementById("routeDistance");
    const timeElement = document.getElementById("routeTime");
    if (!mapElement || requestId !== routeMapRequestId) {
        return;
    }

    const geometry = routeData.geometry;
    const destination = routeData.destination;
    const stops = routeData.ordered_stops;
    if (
        !Array.isArray(stops) ||
        stops.length === 0 ||
        stops.some(function (stop) {
            return !stop || typeof stop !== "object";
        }) ||
        !geometry ||
        geometry.type !== "LineString" ||
        !Array.isArray(geometry.coordinates) ||
        geometry.coordinates.length < 2 ||
        !destination ||
        typeof destination !== "object" ||
        !Number.isFinite(routeData.distance_meters) ||
        routeData.distance_meters < 0 ||
        !Number.isFinite(routeData.duration_seconds) ||
        routeData.duration_seconds < 0 ||
        geometry.coordinates.some(function (coordinate) {
            return !Array.isArray(coordinate) ||
                coordinate.length < 2 ||
                !Number.isFinite(coordinate[0]) ||
                !Number.isFinite(coordinate[1]) ||
                coordinate[0] < -180 || coordinate[0] > 180 ||
                coordinate[1] < -90 || coordinate[1] > 90;
        })
    ) {
        clearDeliveryRoute("The routing service returned an incomplete route.");
        return;
    }

    const stopsWithCoordinates = stops.map(function (stop) {
        return {
            ...stop,
            latitude: Number(stop.latitude),
            longitude: Number(stop.longitude)
        };
    });
    const destinationCoordinates = {
        latitude: Number(destination.latitude),
        longitude: Number(destination.longitude)
    };
    const allLocations = stopsWithCoordinates.concat(destinationCoordinates);
    if (allLocations.some(function (location) {
        return !Number.isFinite(location.latitude) ||
            !Number.isFinite(location.longitude) ||
            location.latitude < -90 || location.latitude > 90 ||
            location.longitude < -180 || location.longitude > 180;
    })) {
        clearDeliveryRoute(
            "The route includes a stop without valid stored coordinates."
        );
        return;
    }

    displayRouteStopOrder(routeData);
    if (distanceElement) {
        distanceElement.textContent =
            `${(routeData.distance_meters / 1000).toFixed(2)} km (road route)`;
    }
    if (timeElement) {
        timeElement.textContent =
            `${Math.round(routeData.duration_seconds / 60)} min (road estimate)`;
    }

    const leaflet = await waitForMapProvider();
    if (requestId !== routeMapRequestId) {
        return;
    }
    if (!leaflet) {
        if (statusElement) {
            statusElement.textContent =
                `Routing succeeded, but the map cannot be displayed: ${window.mapProviderError || "map library unavailable"}. ` +
                "The stop order and road distance/time from OSRM are shown below.";
        }
        return;
    }

    if (!routeMapInstance) {
        let map;
        try {
            map = leaflet.map(mapElement, { minZoom: 1 });
            map.setView(
                [stopsWithCoordinates[0].latitude, stopsWithCoordinates[0].longitude],
                13
            );
            addOpenStreetMapLayer(map, function () {
                routeMapTileError = true;
                if (statusElement && requestId === routeMapRequestId) {
                    statusElement.textContent =
                        `OSRM returned ${stops.length} pickup stop${stops.length === 1 ? "" : "s"} and the final NGO destination. Map tiles are unavailable; route geometry and ordered stops are shown.`;
                }
            });
            routeMapInstance = map;
        } catch (error) {
            console.error("Route map initialization failed:", error);
            if (map) {
                map.remove();
            }
            mapElement.replaceChildren();
            if (statusElement) {
                statusElement.textContent =
                    "Routing succeeded, but the map could not be initialized. The stop order and OSRM road distance/time are shown below.";
            }
            return;
        }
    }

    routeMapLayers.forEach(function (layer) {
        routeMapInstance.removeLayer(layer);
    });
    routeMapLayers = [];

    const routeLayer = leaflet.geoJSON(geometry, {
        style: { color: "#16845b", weight: 5 }
    }).addTo(routeMapInstance);
    routeMapLayers.push(routeLayer);

    stopsWithCoordinates.forEach(function (stop) {
        const popup = document.createElement("div");
        popup.textContent =
            `Pickup ${stop.route_order}: ${stop.food_name} — ${stop.pickup_location}`;
        const marker = leaflet.marker([stop.latitude, stop.longitude])
            .addTo(routeMapInstance)
            .bindPopup(popup);
        routeMapLayers.push(marker);
    });

    const destinationPopup = document.createElement("div");
    destinationPopup.textContent =
        `Final destination: ${destination.organization_name} — ${destination.location}`;
    const destinationMarker = leaflet.marker([
        destinationCoordinates.latitude,
        destinationCoordinates.longitude
    ]).addTo(routeMapInstance).bindPopup(destinationPopup);
    routeMapLayers.push(destinationMarker);

    routeMapInstance.invalidateSize();
    routeMapInstance.fitBounds(
        routeLayer.getBounds(),
        { padding: [30, 30], animate: false }
    );

    if (statusElement) {
        const routeDescription = routeData.starts_at_destination
            ? `Route starts and ends at this NGO and visits ${stops.length} self-pickup stop${stops.length === 1 ? "" : "s"}.`
            : `Route visits ${stops.length} pickup stop${stops.length === 1 ? "" : "s"}, followed by the final NGO destination.`;
        statusElement.textContent = routeMapTileError
            ? `OSRM returned the route. Map tiles are unavailable; route geometry and ordered stops are shown. ${routeDescription}`
            : `OSRM route planned. ${routeDescription}`;
    }
}

function updateDeliveryRouteSelectionSummary() {
    const selector = document.getElementById("deliverySelector");
    const summary = document.getElementById("routeSelectionSummary");
    if (!selector || !summary) {
        return [];
    }

    const selected = Array.from(selector.selectedOptions).filter(function (option) {
        return Boolean(option.value);
    });
    if (selected.length === 0) {
        summary.textContent = "No deliveries selected.";
        return [];
    }

    summary.textContent =
        `${selected.length} ${selected.length === 1 ? "delivery" : "deliveries"} selected: ` +
        selected.map(function (option) {
            return `#${option.value}`;
        }).join(", ");
    return selected;
}

function populateDeliveryRouteSelector(deliveries, role) {
    const selector = document.getElementById("deliverySelector");
    if (!selector) {
        return;
    }

    const pickupMethod =
        role === "ngo" ? "SELF_PICKUP" : "VOLUNTEER";
    const selectedIds = new Set(
        Array.from(selector.selectedOptions).map(function (option) {
            return option.value;
        })
    );
    const activeStatuses = pickupMethod === "SELF_PICKUP"
        ? new Set(["PENDING"])
        : new Set(["PENDING", "ASSIGNED", "PICKED_UP", "IN_TRANSIT"]);
    const routeDeliveries = deliveries.filter(function (delivery) {
        return String(delivery.pickup_method || "").toUpperCase() === pickupMethod &&
            activeStatuses.has(String(delivery.status || "").toUpperCase()) &&
            (
                role !== "ngo" ||
                pickupMethod === "SELF_PICKUP" ||
                delivery.volunteer_id !== null
            );
    });

    selector.replaceChildren();
    routeDeliveries.forEach(function (delivery) {
        const option = document.createElement("option");
        option.value = String(delivery.id);
        option.dataset.ngoId = String(delivery.ngo_id);
        option.textContent =
            `Delivery #${delivery.id} · Donation #${delivery.donation_id} · ${delivery.status}`;
        option.selected = selectedIds.has(option.value);
        selector.appendChild(option);
    });

    if (routeDeliveries.length === 0) {
        const option = document.createElement("option");
        option.value = "";
        option.disabled = true;
        option.textContent = pickupMethod === "SELF_PICKUP"
            ? "No scheduled self-pickups are available to route"
            : role === "ngo"
                ? "No active volunteer deliveries assigned to one of your volunteers"
                : "No active deliveries assigned to you";
        selector.appendChild(option);
    }

    if (routeDeliveries.length === 0) {
        clearDeliveryRoute(
            pickupMethod === "SELF_PICKUP"
                ? "No scheduled self-pickup deliveries are available to route."
                : "No active volunteer deliveries are available to route."
        );
    }
    const selected = updateDeliveryRouteSelectionSummary();
    if (routeDeliveries.length > 0 && selected.length === 0) {
        clearDeliveryRoute("Select one or more active deliveries to plan a route.");
    }
}

async function optimizeSelectedDeliveryRoute() {
    const role = normalizeRole(getLoggedInUser()?.role);
    if (role !== "ngo" && role !== "volunteer") {
        if (!getToken()) {
            requireLogin();
            return;
        }
        clearDeliveryRoute(
            "Only an NGO or an assigned volunteer can plan this route."
        );
        return;
    }
    if (!requireRole(role)) {
        return;
    }

    const pickupMethod =
        role === "ngo" ? "SELF_PICKUP" : "VOLUNTEER";
    const selector = document.getElementById("deliverySelector");
    const selectedOptions = selector
        ? Array.from(selector.selectedOptions)
            .filter(function (option) {
                return Boolean(option.value);
            })
        : [];
    const selectedIds = selectedOptions.map(function (option) {
        return Number(option.value);
    });
    if (selectedIds.length === 0) {
        clearDeliveryRoute("Select one or more active deliveries first.");
        return;
    }

    const ngoIds = new Set(selectedOptions.map(function (option) {
        return option.dataset.ngoId;
    }).filter(Boolean));
    if (ngoIds.size > 1) {
        clearDeliveryRoute(
            "Invalid selection: these deliveries go to different NGOs. Select deliveries for one NGO only."
        );
        return;
    }

    clearDeliveryRoute("Calculating route for the selected deliveries…");
    const requestId = ++routeMapRequestId;
    const button = document.getElementById("optimizeDeliveryRouteButton");
    if (button) {
        routeButtonState = {
            html: button.innerHTML,
            disabled: button.disabled
        };
        button.disabled = true;
        button.textContent = "Optimizing route…";
    }
    try {
        const result = await apiRequest(
            "/delivery/optimize-route",
            {
                method: "POST",
                body: JSON.stringify({
                    delivery_ids: selectedIds,
                    pickup_method: pickupMethod
                })
            }
        );
        if (requestId !== routeMapRequestId) {
            return;
        }
        if (!result || !result.success) {
            clearDeliveryRoute(
                result?.error || "The service could not optimize this route."
            );
            return;
        }

        const routeData = result.data;
        const routedIds = routeData && Array.isArray(routeData.ordered_stops)
            ? routeData.ordered_stops.map(function (stop) {
                return stop ? Number(stop.delivery_id) : NaN;
            })
            : [];
        const selectedIdSet = new Set(selectedIds);
        if (
            !routeData ||
            !Array.isArray(routeData.ordered_stops) ||
            routeData.ordered_stops.length !== selectedIds.length ||
            routedIds.some(function (id) {
                return !selectedIdSet.has(id);
            }) ||
            new Set(routedIds).size !== selectedIds.length ||
            routeData.ordered_stops.some(function (stop, index) {
                return !stop || Number(stop.route_order) !== index + 1;
            }) ||
            !routeData.destination ||
            !routeData.geometry
        ) {
            clearDeliveryRoute(
                "The service returned an incomplete route for the selected deliveries."
            );
            return;
        }

        await renderOptimizedDeliveryRoute(routeData, requestId);
    } catch (error) {
        if (requestId !== routeMapRequestId) {
            return;
        }
        console.error("Multi-stop route optimization error:", error);
        clearDeliveryRoute(
            "Could not reach the routing service. Check your connection and try again."
        );
    } finally {
        if (requestId === routeMapRequestId) {
            restoreRouteButton();
        }
    }
}

async function loadNGODeliveryRoute() {
    if (!requireRole("ngo")) {
        return;
    }

    try {
        const result = await apiRequest(
            "/delivery/my-deliveries",
            { method: "GET" }
        );
        if (!result || !result.success || !Array.isArray(result.data)) {
            ngoRouteDeliveries = [];
            clearDeliveryRoute(
                result?.error || "Could not load this NGO's deliveries."
            );
            return;
        }
        ngoRouteDeliveries = result.data;
        populateDeliveryRouteSelector(result.data, "ngo");
    } catch (error) {
        console.error("NGO delivery route error:", error);
        ngoRouteDeliveries = [];
        clearDeliveryRoute(
            "Could not reach the service while loading deliveries."
        );
    }
}


/* =========================================================
   END OF SCRIPT
   ========================================================= */