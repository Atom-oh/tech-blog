{{- define "mesh-app.host" -}}
{{ .Values.name }}.{{ .Release.Namespace }}.svc.cluster.local
{{- end }}
{{- define "mesh-app.image" -}}
{{- if .Values.image.digest -}}
{{ .Values.image.repository }}@{{ .Values.image.digest }}
{{- else -}}
{{ .Values.image.repository }}:{{ required "image.digest 또는 image.tag가 필요합니다" .Values.image.tag }}
{{- end -}}
{{- end }}
