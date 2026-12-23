#!/bin/sh
# install.sh: build the phosh tile and install everything. install.sh remove: take it all away, the counts stay.
set -e
cd "$(dirname "$0")"
P=$(pkg-config --variable=libdir phosh-plugins 2>/dev/null || echo /usr/lib64)/phosh/plugins
S=/usr/share
if [ "$1" = remove ]; then
	sudo systemctl disable --now motiond || true
	sudo rm -f /usr/local/bin/op6t-steps /usr/local/bin/motiond /usr/local/lib/motiond/see.py /etc/systemd/system/motiond.service \
		$S/applications/ru.toxblh.Op6tSteps.desktop $S/icons/hicolor/symbolic/apps/ru.toxblh.Op6tSteps-symbolic.svg \
		"$P/op6t-steps.plugin" "$P/libphosh-plugin-op6t-steps.so"
	exit
fi
python3 op6t-steps.py --selftest
sudo install -Dm644 see.py /usr/local/lib/motiond/see.py
sudo install -Dm755 motiond.py /usr/local/bin/motiond
sudo install -Dm644 data/motiond.service /etc/systemd/system/motiond.service
sudo systemctl daemon-reload
sudo systemctl enable --now motiond
sudo install -Dm755 op6t-steps.py /usr/local/bin/op6t-steps
sudo install -Dm644 -t $S/applications data/ru.toxblh.Op6tSteps.desktop
sudo install -Dm644 -t $S/icons/hicolor/symbolic/apps data/ru.toxblh.Op6tSteps-symbolic.svg
sudo gtk-update-icon-cache -f $S/icons/hicolor || true
if pkg-config --exists phosh-plugins; then
	cc -shared -fPIC -O2 -Wall -o libphosh-plugin-op6t-steps.so phosh/phosh-steps.c $(pkg-config --cflags --libs gtk+-3.0 gio-unix-2.0 phosh-plugins)
	sudo install -Dm644 -t "$P" libphosh-plugin-op6t-steps.so
	sed "s|^Plugin=.*|Plugin=$P/libphosh-plugin-op6t-steps.so|" phosh/op6t-steps.plugin | sudo tee "$P/op6t-steps.plugin" >/dev/null
	echo "Add op6t-steps to: gsettings get mobi.phosh.shell.plugins quick-settings, then log in again"
fi
