from django.contrib import admin

from apps.tdda.models import TddaExpenseItem, TddaRecord

admin.site.register(TddaRecord)
admin.site.register(TddaExpenseItem)
