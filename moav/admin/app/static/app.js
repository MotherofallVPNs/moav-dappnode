// Copy buttons, and the buttons that change something. No other script runs on these pages.
function say(text, isError, id) {
    var box = document.getElementById(id || "form-msg");
    if (!box) { return; }
    box.textContent = text;
    box.className = "hint" + (isError ? " error" : "");
}

// Every change carries X-Moav-Admin: the server refuses one without it, so that a page
// on another site cannot make the browser send one with the saved password.
function change(method, url, body) {
    var headers = { "X-Moav-Admin": "1" };
    var init = { method: method, headers: headers, credentials: "same-origin" };
    if (body !== undefined) {
        headers["Content-Type"] = "application/json";
        init.body = JSON.stringify(body);
    }
    return fetch(url, init).then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
            if (!response.ok) { throw new Error(data.error || ("HTTP " + response.status)); }
            return data;
        });
    });
}

document.addEventListener("click", function (event) {
    var copy = event.target.closest("[data-copy]");
    if (copy) {
        var source = document.getElementById(copy.getAttribute("data-copy"));
        if (!source || !navigator.clipboard) { return; }
        navigator.clipboard.writeText(source.textContent).then(function () {
            var was = copy.textContent;
            copy.textContent = "Copied";
            setTimeout(function () { copy.textContent = was; }, 1500);
        });
        return;
    }
    var action = event.target.closest("[data-method]");
    if (action) {
        var question = action.getAttribute("data-confirm");
        if (question && !window.confirm(question)) { return; }
        action.disabled = true;
        say("Working. The server is being updated, which takes several seconds.", false);
        change(action.getAttribute("data-method"), action.getAttribute("data-url")).then(function () {
            var go = action.getAttribute("data-go");
            if (go === "reload") { window.location.reload(); } else { window.location.href = go; }
        }).catch(function (error) {
            action.disabled = false;
            say(error.message, true);
        });
    }
});

document.addEventListener("submit", function (event) {
    var pw = event.target.closest("[data-password]");
    if (pw) {
        event.preventDefault();
        var current = pw.elements.current.value;
        var go = pw.querySelector("button");
        go.disabled = true;
        say("Working.", false);
        change("POST", "/api/admin/password", { current: current }).then(function (data) {
            pw.elements.current.value = "";
            document.getElementById("pw-form-box").hidden = true;
            document.getElementById("new-password").textContent = data.password;
            document.getElementById("pw-page-note").textContent = data.package_page_updated
                ? "The package's page in the DappNode admin UI now shows it as admin-password."
                : "The package's page in the DappNode admin UI could not be updated yet; this service keeps trying. Until then it shows the old password.";
            document.getElementById("pw-result").hidden = false;
        }).catch(function (error) {
            go.disabled = false;
            say(error.message, true);
        });
        return;
    }
    var host = event.target.closest("[data-host]");
    if (host) {
        event.preventDefault();
        var picked = host.querySelector("input[name=bundle_host]:checked");
        if (!picked) { return; }
        say("Saving.", false, "host-msg");
        change("POST", "/api/settings", { bundle_host: picked.value }).then(function () {
            window.location.reload();
        }).catch(function (error) { say(error.message, true, "host-msg"); });
        return;
    }
    var form = event.target.closest("[data-create]");
    if (!form) { return; }
    event.preventDefault();
    var name = form.elements.name.value.trim();
    var count = parseInt(form.elements.count.value, 10) || 1;
    var button = form.querySelector("button");
    button.disabled = true;
    say("Creating. The server is being updated, which takes several seconds.", false);
    change("POST", "/api/users", { name: name, count: count }).then(function (data) {
        window.location.href = data.created.length === 1 ? "/users/" + encodeURIComponent(data.created[0]) : "/users";
    }).catch(function (error) {
        button.disabled = false;
        say(error.message, true);
    });
});
