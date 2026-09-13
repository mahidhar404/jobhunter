-- Source for Desktop "OmniDex" (bundle path defaults to Omnidex.app).
-- Rebuild with custom icon: ./dashboard/rebuild_desktop_app.sh
--
-- Thin client (Mac): do NOT start local dashboard/server.py.
-- Opens the Windows Tailscale HTTPS dashboard in the default browser.
-- Override URL: JOB_HUNTER_DASHBOARD_URL=https://...
--
-- Local Mac :8787 LaunchAgent should stay unloaded (Windows is source of truth).

property jhDashboardURL : "https://spiderman.tail393012.ts.net"

on jhResolveURL()
	try
		set envURL to do shell script "/usr/bin/printenv JOB_HUNTER_DASHBOARD_URL"
		if envURL is not "" then return envURL as text
	end try
	return jhDashboardURL
end jhResolveURL

on jhOpenDashboard()
	set dashURL to my jhResolveURL()
	do shell script "/usr/bin/open " & quoted form of dashURL
end jhOpenDashboard

on run
	try
		my jhOpenDashboard()
	on error errMsg number errNum
		display alert "OmniDex failed" message (errMsg as text) as critical buttons {"OK"} default button "OK"
	end try
end run

on reopen
	-- Dock re-click while applet is still in memory: open/focus the URL again.
	try
		my jhOpenDashboard()
	on error errMsg number errNum
		display alert "OmniDex failed" message (errMsg as text) as critical buttons {"OK"} default button "OK"
	end try
end reopen
