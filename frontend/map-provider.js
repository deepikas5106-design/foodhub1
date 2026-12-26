(function () {
    if (window.mapProviderPromise) {
        return;
    }

    const leafletVersion = "1.9.4";
    const cdnRoots = [
        `https://cdn.jsdelivr.net/npm/leaflet@${leafletVersion}/dist/`,
        `https://unpkg.com/leaflet@${leafletVersion}/dist/`
    ];

    function loadStylesheet(url) {
        return new Promise(function (resolve) {
            const stylesheet = document.createElement("link");
            stylesheet.rel = "stylesheet";
            stylesheet.href = url;
            stylesheet.addEventListener("load", function () {
                resolve(true);
            }, { once: true });
            stylesheet.addEventListener("error", function () {
                stylesheet.remove();
                resolve(false);
            }, { once: true });
            document.head.appendChild(stylesheet);
        });
    }

    function loadLeaflet(url) {
        return new Promise(function (resolve) {
            if (window.L) {
                resolve(true);
                return;
            }

            const script = document.createElement("script");
            script.src = url;
            script.async = true;
            script.addEventListener("load", function () {
                const loaded = Boolean(window.L);
                if (!loaded) {
                    script.remove();
                }
                resolve(loaded);
            }, { once: true });
            script.addEventListener("error", function () {
                script.remove();
                resolve(false);
            }, { once: true });
            document.head.appendChild(script);
        });
    }

    function loadWithFallback(asset, loader, index) {
        if (index >= cdnRoots.length) {
            return Promise.resolve(false);
        }

        return loader(`${cdnRoots[index]}${asset}`).then(function (loaded) {
            return loaded
                ? true
                : loadWithFallback(asset, loader, index + 1);
        });
    }

    window.mapProviderPromise = Promise.all([
        loadWithFallback("leaflet.css", loadStylesheet, 0),
        loadWithFallback("leaflet.js", loadLeaflet, 0)
    ]).then(function (results) {
        if (results.every(Boolean) && window.L) {
            window.mapProviderError = null;
            window.dispatchEvent(new Event("map-provider-ready"));
            return true;
        }

        window.mapProviderError =
            "Leaflet could not be loaded from jsDelivr or unpkg. Check the network connection and reload the page.";
        window.dispatchEvent(new Event("map-provider-failed"));
        return false;
    });
})();
