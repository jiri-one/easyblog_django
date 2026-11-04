import pytest
from bs4 import BeautifulSoup
from django.contrib.auth.models import Permission, User

from jiri_one.forms import PostAdminForm
from jiri_one.models import Author, Post, Tag


@pytest.fixture
def post_as_html(db):
    author = Author.objects.create(nick="Test", first_name="Test", last_name="Test")
    return Post.objects.create(title_cze="Starý", content_cze="<p>Text</p>", author=author, edit_as_html=True)


def test_post_written_as_html_gets_a_text_area(admin_client, post_as_html):
    page = admin_client.get(f"/admin/jiri_one/post/{post_as_html.id}/change/").content.decode()
    assert '<textarea name="content_cze"' in page
    assert "trix-editor" not in page


@pytest.mark.django_db
def test_new_post_gets_the_editor(admin_client):
    page = admin_client.get("/admin/jiri_one/post/add/").content.decode()
    assert "trix-editor" in page
    # Trix from the blog's static files, not the old 2.1.3 that prose loads from unpkg
    assert "trix/trix.umd.min.js" in page and "unpkg.com" not in page
    assert "js/editor.js" in page and "prose/editor.js" not in page


def test_staff_who_may_only_view_posts(client, post_as_html):
    viewer = User.objects.create_user("viewer", is_staff=True)
    viewer.user_permissions.add(Permission.objects.get(codename="view_post"))
    client.force_login(viewer)
    assert client.get(f"/admin/jiri_one/post/{post_as_html.id}/change/").status_code == 200


@pytest.fixture
def tag(db):
    return Tag.objects.create(name_cze="Test", desc_cze="Testovací kategorie", order=1)


@pytest.fixture
def post_data(tag):
    return {"title_cze": "Nový příspěvek", "content_cze": "<p>Text příspěvku</p>", "tags": [str(tag.pk)]}


def test_new_post_uses_the_only_author_and_ignores_submitted_author(admin_client, post_as_html, post_data):
    post_data["author"] = str(post_as_html.author_id + 1000)
    response = admin_client.post("/admin/jiri_one/post/add/", post_data)
    assert response.status_code == 302
    post = Post.objects.get(title_cze=post_data["title_cze"])
    assert post.author == post_as_html.author
    assert list(post.tags.values_list("pk", flat=True)) == [int(post_data["tags"][0])]


@pytest.mark.parametrize("author_count, error_code", [(0, "missing_author"), (2, "ambiguous_author")])
def test_new_post_requires_an_unambiguous_owner(admin_client, post_data, author_count, error_code):
    for number in range(author_count):
        Author.objects.create(nick=str(number), first_name="Test", last_name="Test")
    response = admin_client.post("/admin/jiri_one/post/add/", post_data)
    assert response.status_code == 200
    form = response.context["adminform"].form
    assert [error.code for error in form.non_field_errors().as_data()] == [error_code]
    assert not Post.objects.exists()


def test_edit_keeps_original_author_with_multiple_authors(admin_client, post_as_html, post_data):
    other = Author.objects.create(nick="Other", first_name="Other", last_name="Author")
    original_author_id = post_as_html.author_id
    post_data.update(author=str(other.pk), edit_as_html="on")
    response = admin_client.post(f"/admin/jiri_one/post/{post_as_html.pk}/change/", post_data)
    assert response.status_code == 302
    post_as_html.refresh_from_db()
    assert post_as_html.author_id == original_author_id
    assert post_as_html.title_cze == post_data["title_cze"]
    assert list(post_as_html.tags.values_list("pk", flat=True)) == [int(post_data["tags"][0])]


@pytest.mark.parametrize("change", [False, True])
@pytest.mark.parametrize("submitted_tags", [None, [], [""]])
def test_tags_are_required_on_add_and_change(admin_client, post_as_html, post_data, tag, change, submitted_tags):
    post_as_html.tags.add(tag)
    original_title = post_as_html.title_cze
    if submitted_tags is None:
        post_data.pop("tags")
    else:
        post_data["tags"] = submitted_tags
    url = f"/admin/jiri_one/post/{post_as_html.pk}/change/" if change else "/admin/jiri_one/post/add/"
    response = admin_client.post(url, post_data)
    assert response.status_code == 200
    assert "tags" in response.context["adminform"].form.errors
    assert Post.objects.count() == 1
    post_as_html.refresh_from_db()
    assert post_as_html.title_cze == original_title
    assert list(post_as_html.tags.all()) == [tag]


def test_legacy_untagged_post_must_get_a_tag_on_edit(admin_client, post_as_html, post_data):
    assert not post_as_html.tags.exists()
    post_data.pop("tags")
    response = admin_client.post(f"/admin/jiri_one/post/{post_as_html.pk}/change/", post_data)
    assert response.status_code == 200
    assert response.context["adminform"].form.errors.as_data()["tags"][0].code == "required"


@pytest.mark.parametrize("content", ["", " \n ", "<div><br></div>", "<p>&nbsp; \u200b</p>"])
@pytest.mark.parametrize("change", [False, True])
def test_empty_content_is_rejected(admin_client, post_as_html, post_data, content, change):
    post_data["content_cze"] = content
    url = f"/admin/jiri_one/post/{post_as_html.pk}/change/" if change else "/admin/jiri_one/post/add/"
    response = admin_client.post(url, post_data)
    assert response.status_code == 200
    assert response.context["adminform"].form.errors.as_data()["content_cze"][0].code == "required"
    assert Post.objects.count() == 1
    post_as_html.refresh_from_db()
    assert post_as_html.content_cze == "<p>Text</p>"


@pytest.mark.parametrize("content", ['<img src="/files/test.jpg">', '<video src="/files/test.mp4"></video>'])
def test_content_does_not_need_text_if_it_contains_media(post_as_html, post_data, content):
    post_data.update(content_cze=content, edit_as_html="on")
    form = PostAdminForm(data=post_data, instance=post_as_html)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["content_cze"] == content


@pytest.mark.django_db
def test_add_form_has_no_author_and_exposes_required_editor_attributes(admin_client):
    response = admin_client.get("/admin/jiri_one/post/add/")
    form = response.context["adminform"].form
    assert "author" not in form.fields
    assert form.fields["tags"].required
    page = BeautifulSoup(response.content, "html.parser")
    editor = page.select_one("trix-editor#id_content_cze")
    assert editor is not None and editor.has_attr("required")
    assert page.select_one("label[for=id_content_cze]") is not None
    assert page.select_one("input#id_content_cze_input[name=content_cze][type=hidden]") is not None
    optional_editor = page.select_one("trix-editor#id_content_eng")
    assert optional_editor is not None and not optional_editor.has_attr("required")
    assert page.select_one("select#id_tags[required][multiple]") is not None
    assert page.select_one("[name=author]") is None
    assert page.select_one('link[href$="css/admin-validation.css"]') is not None
    assert page.select_one('script[src$="js/admin-validation.js"]') is not None


def test_change_form_hides_author_and_preserves_raw_html_widget(admin_client, post_as_html):
    response = admin_client.get(f"/admin/jiri_one/post/{post_as_html.pk}/change/")
    assert "author" not in response.context["adminform"].form.fields
    page = BeautifulSoup(response.content, "html.parser")
    assert page.select_one("textarea#id_content_cze[required]") is not None
    assert page.select_one("[name=author]") is None


def test_server_errors_are_attached_to_visible_editor_and_other_fields(admin_client, post_as_html):
    response = admin_client.post("/admin/jiri_one/post/add/", {})
    page = BeautifulSoup(response.content, "html.parser")
    assert page.select_one(".field-content_cze .errors trix-editor[aria-invalid=true][required]") is not None
    assert page.select_one(".field-title_cze .errors input[aria-invalid=true]") is not None
    assert page.select_one(".field-tags .errors select[aria-invalid=true]") is not None
    assert page.select_one("trix-editor[aria-describedby=id_content_cze_error]") is not None
    assert page.select_one("#id_content_cze_error.errorlist") is not None


def test_unique_title_server_error_does_not_save_post(admin_client, post_as_html, post_data):
    post_data["title_cze"] = post_as_html.title_cze
    response = admin_client.post("/admin/jiri_one/post/add/", post_data)
    assert response.status_code == 200
    assert response.context["adminform"].form.errors.as_data()["title_cze"][0].code == "unique"
    page = BeautifulSoup(response.content, "html.parser")
    assert page.select_one(".field-title_cze .errors .errorlist") is not None
    assert Post.objects.count() == 1
