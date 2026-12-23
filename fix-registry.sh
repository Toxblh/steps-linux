#!/bin/sh
# Bring the SEE algorithms back (amd, tilt, sig_motion, tilt_to_wake, mag_cal, gyro_cal, gravity, rotv...).
# droid-juicer unpacked the sensor JSONs with mtime 1970, so the SLPI takes them all for new and parses them
# again. Without /sys/devices/soc0/hw_platform it does not filter them by platform, and
# sns_{amd,tilt}_sw_disabled.json (meant for soc 339/340) overrides "enabled". Takes effect when the SLPI boots.
# fix-registry.sh [undo]
set -e
cd "${SENSORS_DIR:-/var/lib/droid-juicer/sensors/sensors}/config"
if [ "$1" = undo ]; then
	for f in amd tilt; do mv ../sns_${f}_sw_disabled.json.off sns_${f}_sw_disabled.json; done
	touch -d @2075005 ./*.json
else
	for f in amd tilt; do
		[ ! -e sns_${f}_sw_disabled.json ] || mv sns_${f}_sw_disabled.json ../sns_${f}_sw_disabled.json.off
	done
	# the mtime Android has recorded for them in registry/sns_reg_config
	touch -d @1230768000 ./*.json
fi
