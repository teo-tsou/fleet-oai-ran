{{- /*
Defense in depth: the hub checks every setting by type before it writes it (IntEdge app_settings); the chart refuses to
render anything else, so no value can carry a line, a quote or a word into the DU's configuration or a manifest.
*/ -}}
{{- define "du.check" -}}
{{- $s := .Values.settings -}}
{{- $p := .Values.platform -}}
{{- if not (regexMatch "^[0-9a-f]{2}(:[0-9a-f]{2}){5}$" (toString $s.ruMac)) }}{{ fail "settings.ruMac: not a MAC address" }}{{ end -}}
{{- if not (has (toString $s.antennas) (list "4" "2")) }}{{ fail "settings.antennas: 4 or 2" }}{{ end -}}
{{- if not (has (toString $s.bandwidth) (list "100" "60" "40")) }}{{ fail "settings.bandwidth: 100, 60 or 40" }}{{ end -}}
{{- if ne (toString $s.numerology) "1" }}{{ fail "settings.numerology: 1" }}{{ end -}}
{{- if not (has (toString $s.band) (list "77" "78")) }}{{ fail "settings.band: 77 or 78" }}{{ end -}}
{{- range $k := list "ssbArfcn" "pointAArfcn" "coresetZero" "tac" "duId" "cores" }}
{{- if not (regexMatch "^[0-9]{1,8}$" (toString (index $s $k))) }}{{ fail (printf "settings.%s: a whole number" $k) }}{{ end -}}
{{- end -}}
{{- if not (regexMatch "^([0-9]{1,2})?$" (toString $s.eaxcPrachOffset)) }}{{ fail "settings.eaxcPrachOffset: a whole number or empty" }}{{ end -}}
{{- if not (regexMatch "^[0-9]{3}$" (toString $s.mcc)) }}{{ fail "settings.mcc: 3 digits" }}{{ end -}}
{{- if not (regexMatch "^[0-9]{2,3}$" (toString $s.mnc)) }}{{ fail "settings.mnc: 2 or 3 digits" }}{{ end -}}
{{- if not (regexMatch "^(0000:[0-9a-f]{2}:[0-1][0-9a-f]\\.[0-7])?$" (toString $s.vfPci)) }}{{ fail "settings.vfPci: a PCI address or empty" }}{{ end -}}
{{- if lt (int $s.cores) 8 }}{{ fail "settings.cores: at least 8" }}{{ end -}}
{{- if not (regexMatch "^15b3$" (toString $p.vfVendor)) }}{{ fail "platform.vfVendor: a ConnectX VF (15b3)" }}{{ end -}}
{{- if not (regexMatch "^[0-9a-f]{4}$" (toString $p.vfDevice)) }}{{ fail "platform.vfDevice: four hex digits" }}{{ end -}}
{{- if not (regexMatch "^[0-9]{4}$" (toString $p.mtu)) }}{{ fail "platform.mtu: a number" }}{{ end -}}
{{- if not (regexMatch "^[a-z0-9]([a-z0-9-]{0,18}[a-z0-9])?$" (toString $p.pool)) }}{{ fail "platform.pool: a pool name" }}{{ end -}}
{{- end -}}
