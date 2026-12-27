const API = "/donations";

let selectedId = null;

let selectedStatus = null;

const workflowRules = {
    available: ["matches-btn", "reserve-btn", "history-btn"],
    reserved: ["accept-btn", "history-btn"],
    accepted: ["assign-btn", "history-btn"],
    pickup_assigned: ["collect-btn", "history-btn"],
    collected: ["deliver-btn", "history-btn"],
    delivered: ["history-btn"],
    expired: ["history-btn"],
    cancelled: ["history-btn"],
};

const workflowButtons = [
    "matches-btn",
    "reserve-btn",
    "accept-btn",
    "assign-btn",
    "collect-btn",
    "deliver-btn",
    "history-btn",
];

function updateWorkflowButtons(status = null) {
    selectedStatus = status;

    const allowed = workflowRules[status] || [];

    workflowButtons.forEach(id => {
        const button = document.getElementById(id);
        button.disabled = !allowed.includes(id);
    });
}

const $ = (id) => document.getElementById(id);

function show(data) {
    $("response-output").textContent =
        typeof data === "string"
            ? data
            : JSON.stringify(data, null, 2);
}

async function request(path = "", options = {}) {
    const response = await fetch(`${API}${path}`, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...options.headers,
        },
    });

    const data = await response.json();

    if (!response.ok) {
        throw new Error(
            typeof data.detail === "string"
                ? data.detail
                : JSON.stringify(data.detail)
        );
    }

    return data;
}

function post(path, payload) {
    return request(path, {
        method: "POST",
        body: JSON.stringify(payload),
    });
}

function value(id) {
    return $(id).value;
}

function number(id) {
    const result = Number(value(id));

    if (!value(id) || !Number.isFinite(result)) {
        throw new Error(`Enter a valid ${id}.`);
    }

    return result;
}

function timestamp(id) {
    const date = new Date(value(id));

    if (Number.isNaN(date.getTime())) {
        throw new Error(`Enter a valid ${id}.`);
    }

    return date.toISOString();
}

function requireSelection() {
    if (selectedId === null) {
        throw new Error("Select a donation first.");
    }

    return selectedId;
}

function selectDonation(donation) {
    if (selectedId !== donation.id) {
        $("match-results").replaceChildren();
        $("history-results").replaceChildren();
    }

    selectedId = donation.id;
    updateWorkflowButtons(donation.status);

    $("selected-donation").textContent =
        `#${donation.id} — ${donation.food_name} (${donation.status})`;

    document.querySelectorAll(".donation-card").forEach(card => {
        card.classList.toggle(
            "selected",
            Number(card.dataset.id) === selectedId
        );
    });
}

function updateMetrics(donations) {
    const activeStatuses = [
        "reserved",
        "accepted",
        "pickup_assigned",
        "collected"
    ];

    const total = donations.length;

    const available = donations.filter(
        donation => donation.status === "available"
    ).length;

    const active = donations.filter(
        donation => activeStatuses.includes(donation.status)
    ).length;

    const deliveredMeals = donations
        .filter(donation => donation.status === "delivered")
        .reduce(
            (total, donation) =>
                total + donation.quantity_meals,
            0
        );

    $("metric-total").textContent = total;
    $("metric-available").textContent = available;
    $("metric-active").textContent = active;
    $("metric-delivered").textContent = deliveredMeals;
}

async function loadDonations() {
    const donations = await request();
    const list = $("donation-list");

    updateMetrics(donations);

    list.replaceChildren();

    if (!donations.length) {
        list.textContent = "No donations available.";
        return;
    }

    donations.forEach(donation => {
        const card = document.createElement("button");

        card.type = "button";
        card.className = "donation-card";
        card.dataset.id = donation.id;

        const title = document.createElement("h3");
        title.textContent =
            `#${donation.id} — ${donation.food_name}`;

        const quantity = document.createElement("p");
        quantity.textContent =
            `${donation.quantity_meals} meals`;

        const status = document.createElement("span");
        status.className = `status status-${donation.status}`;
        status.textContent = donation.status;

        card.append(title, quantity, status);

        card.addEventListener("click", () => {
            selectDonation(donation);
        });

        list.append(card);

        if (donation.id === selectedId) {
            selectDonation(donation);
        }
    });
}

async function runAction(action, refresh = true) {
    try {
        const result = await action();
        show(result);

        if (refresh) {
            await loadDonations();
        }
    } catch (error) {
        show(`Error: ${error.message}`);
    }
}

$("donation-form").addEventListener("submit", event => {
    event.preventDefault();

    runAction(async () => {
        const donation = await post("", {
            donor_id: number("donor-id"),
            food_name: value("food-name"),
            quantity_meals: number("quantity"),
            category: value("category"),
            dietary_type: value("diet"),
            prepared_at: timestamp("prepared-at"),
            pickup_deadline: timestamp("deadline"),
            best_before: timestamp("best-before"),
            latitude: number("latitude"),
            longitude: number("longitude"),
        });

        selectedId = donation.id;
        event.target.reset();

        return donation;
    });
});

$("refresh-btn").addEventListener("click", () => {
    runAction(loadDonations, false);
});
function renderMatches(matches) {
    const container = $("match-results");
    container.replaceChildren();

    const heading = document.createElement("h3");
    heading.textContent = `Matching NGOs (${matches.length})`;
    container.append(heading);

    if (!matches.length) {
        const empty = document.createElement("p");
        empty.textContent = "No matching NGOs found.";
        container.append(empty);
        return;
    }

    matches.forEach((ngo, index) => {
        const card = document.createElement("article");
        card.className = "match-card";

        const rank = document.createElement("span");
        rank.className = "match-rank";
        rank.textContent = `#${index + 1}`;

        const name = document.createElement("h4");
        name.textContent = ngo.ngo_name;

        const score = document.createElement("div");
        score.className = "match-score";
        score.textContent =
            `${ngo.priority_score.toFixed(2)} / 100`;

        const scoreLabel = document.createElement("small");
        scoreLabel.textContent = "Priority Score";

        const distance = document.createElement("p");
        distance.textContent =
            `📍 ${ngo.distance_km} km away`;

        const capacity = document.createElement("p");
        capacity.textContent =
            `🍽 Capacity: ${ngo.capacity_meals} meals`;

        const distanceScore = document.createElement("p");
        distanceScore.textContent =
            `Distance score: ${ngo.distance_score.toFixed(2)}`;

        const utilization = document.createElement("p");
        utilization.textContent =
            `Capacity utilization: ${ngo.capacity_utilization.toFixed(2)}%`;

        const progress = document.createElement("progress");
        progress.max = 100;
        progress.value = ngo.priority_score;
        progress.className = "match-progress";

        const reserve = document.createElement("button");
        reserve.type = "button";
        reserve.textContent = "Reserve";
        reserve.disabled = ngo.is_verified === false;

        reserve.addEventListener("click", () => {
            $("ngo-id").value = ngo.ngo_id;

            runAction(async () => {
                const result = await post(
                    `/${requireSelection()}/reserve`,
                    { ngo_id: ngo.ngo_id }
                );

                $("match-results").replaceChildren();

                return result;
            });
        });

        card.append(rank);

        if (index === 0) {
            card.classList.add("best-match");

            const badge = document.createElement("span");
            badge.className = "best-match-badge";
            badge.textContent = "⭐ Best Match";
            card.append(badge);
        }

        card.append(
            name,
            score,
            scoreLabel,
            progress,
            distance,
            capacity,
            distanceScore,
            utilization,
            reserve
        );

        container.append(card);
    });
}

$("matches-btn").addEventListener("click", () => {
    runAction(async () => {
        const donationId = requireSelection();

        const result = await request(
            `/${donationId}/matches`
        );

        if (selectedId === donationId) {
            renderMatches(result.matches);
        }

        return result;
    }, false);
});

const actions = [
    ["reserve-btn", "reserve", () => ({
        ngo_id: number("ngo-id"),
    })],

    ["accept-btn", "accept", () => ({
        ngo_id: number("ngo-id"),
    })],

    ["assign-btn", "assign-pickup", () => ({
        ngo_id: number("ngo-id"),
        volunteer_id: number("volunteer-id"),
    })],

    ["collect-btn", "collect-pickup", () => ({
        volunteer_id: number("volunteer-id"),
    })],

    ["deliver-btn", "deliver-pickup", () => ({
        volunteer_id: number("volunteer-id"),
    })],
];

actions.forEach(([button, endpoint, payload]) => {
    $(button).addEventListener("click", () => {
        runAction(() => post(
            `/${requireSelection()}/${endpoint}`,
            payload()
        ));
    });
});

$("history-btn").addEventListener("click", () => {
    runAction(async () => {
        const donationId = requireSelection();

        const result = await request(
            `/${donationId}/history`
        );

        if (selectedId === donationId) {
            renderHistory(result);
        }

        return result;
    }, false);
});

function renderHistory(history) {
    const container = $("history-results");
    container.replaceChildren();

    const heading = document.createElement("h3");
    heading.textContent =
        `Custody Timeline (${history.total_events})`;

    container.append(heading);

    if (!history.events.length) {
        const empty = document.createElement("p");
        empty.textContent = "No custody events found.";
        container.append(empty);
        return;
    }

    history.events.forEach(event => {
        const item = document.createElement("article");
        item.className = "timeline-item";

        const marker = document.createElement("div");
        marker.className = "timeline-marker";

        const content = document.createElement("div");
        content.className = "timeline-content";

        const status = document.createElement("span");
        status.className = `status status-${event.new_status}`;
        status.textContent =
            event.new_status.replaceAll("_", " ");

        const actor = document.createElement("p");
        actor.className = "timeline-actor";
        actor.textContent =
            `${event.actor_name || "System"} · ${event.actor_role || "system"}`;

        const description = document.createElement("p");
        description.textContent = event.description || "";

        const time = document.createElement("small");
        time.textContent = event.created_at || "";

        content.append(status, actor, description, time);
        item.append(marker, content);
        container.append(item);
    });
}

loadDonations().catch(error => {
    show(`Error loading donations: ${error.message}`);
});

updateWorkflowButtons();