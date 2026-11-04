from django.contrib import admin
from django.contrib.admin.widgets import AdminTextareaWidget

from .forms import PostAdminForm
from .models import Author, Comment, Post, Tag


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    form = PostAdminForm

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        for name in ("content_cze", "content_eng"):
            if name not in form.base_fields:
                continue
            if obj is not None and obj.edit_as_html:
                # Trix would rebuild the original HTML as soon as it opens it.
                form.base_fields[name].widget = AdminTextareaWidget(attrs={"rows": 30})
            else:
                form.base_fields[name].widget.template_name = "admin/widgets/post_content.html"
        return form


for model in [Author, Comment, Tag]:
    admin.site.register(model)
