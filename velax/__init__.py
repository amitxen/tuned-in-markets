"""VELAX: the VELA tab, a standalone chart with Pine Script indicators (Vela by LuxAlgo + the vela-pinets addon).

Nothing else in the app imports this package. The only places that mention it are the lines tagged "VELAX" in app.py (an import and one
route) and the VELAX block in web/index.html (it builds its own tab button and frame). To remove the tab: delete this folder, web/velax.html,
web/velax/, install-velax.bat, local-patch/velax-tab.patch and apply-velax-patch.bat, and take out those tagged lines.
It has no background threads, no shared state and no effect on the SMC or RVOL tabs.

The chart library is not stored in git: install-velax.bat fetches it from npm and builds web/velax/vendor/velax.bundle.js (see LICENSES.md).
"""
