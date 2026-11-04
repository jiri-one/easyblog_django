import jiri_one.fields
from django.db import migrations, models


def posts_so_far_as_html(apps, schema_editor):
    # Trix would rewrite these hand-authored posts on opening.
    apps.get_model("jiri_one", "Post").objects.update(edit_as_html=True)


class Migration(migrations.Migration):

    dependencies = [
        ('jiri_one', '0003_alter_post_content_cze_alter_post_content_eng'),
    ]

    operations = [
        migrations.AddField(
            model_name='post',
            name='edit_as_html',
            field=models.BooleanField(db_default=False, default=False, help_text='The content is edited as HTML, not in the editor, and saved as written. Unticked, the editor keeps only what it can do itself: no styles, floating pictures or videos.', verbose_name='Edit as HTML'),
        ),
        migrations.AlterField(
            model_name='post',
            name='content_cze',
            field=jiri_one.fields.PostContentField(verbose_name='Post content CZE'),
        ),
        migrations.AlterField(
            model_name='post',
            name='content_eng',
            field=jiri_one.fields.PostContentField(blank=True, default=None, null=True, verbose_name='Post content ENG'),
        ),
        migrations.RunPython(posts_so_far_as_html, migrations.RunPython.noop),
    ]
