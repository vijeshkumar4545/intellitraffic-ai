from django.contrib import admin
from .models import AnalysisResult, ProcessingJob, VideoUpload

admin.site.register(VideoUpload)
admin.site.register(ProcessingJob)
admin.site.register(AnalysisResult)
