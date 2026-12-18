import hmac
import json
from hashlib import sha256
from ipaddress import ip_address, ip_network
from subprocess import Popen
from uuid import uuid4

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db.models import Count, Q, QuerySet
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseForbidden,
    HttpResponseServerError,
    JsonResponse,
)
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.encoding import force_bytes
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from jiri_one.antispam import (
    TURNSTILE_ACTION,
    TurnstileUnavailableError,
    comment_rate_limited,
    get_client_ip,
    turnstile_enabled,
    verify_turnstile,
)
from jiri_one.forms import CommentForm
from jiri_one.models import Comment, Post, Tag
from jiri_one.pictures import UPLOAD_MAX_BYTES, PictureRefusedError, prepare_upload

TagDoesNotExist = Tag.DoesNotExist


async def get_post_html_tags(post_tags: QuerySet[Tag]):
    tags_links = []
    async for tag in post_tags.values():
        tags_links.append(f"""<a href="/tag/{tag["url_cze"]}">{tag["name_cze"]}</a>""")
    return ", ".join(tags_links)


async def get_all_html_tags():
    return "".join(
        [f'<a href="/tag/{tag.url_cze}">{tag.name_cze}</a>' async for tag in Tag.objects.all()]
    )


class PostView(View):
    template_name = "post.html"

    async def render_post(self, request, post, form, status=200):
        all_tags_html = await get_all_html_tags()
        post.html_tags = await get_post_html_tags(Tag.objects.filter(post=post))
        comments = [comment async for comment in Comment.objects.filter(post=post)]
        enabled = turnstile_enabled()
        response = render(
            request,
            self.template_name,
            {
                "post": post,
                "description": post.excerpt(30),
                "comments": comments,
                "all_tags": all_tags_html,
                "comment_form": form,
                "turnstile_site_key": settings.TURNSTILE_SITE_KEY if enabled else "",
                "turnstile_action": TURNSTILE_ACTION,
            },
            status=status,
        )
        response["Cache-Control"] = "no-store"
        return response

    async def get(self, request, url_cze, *args, **kwargs):
        try:
            post = await Post.objects.select_related("author").aget(url_cze=url_cze)
        except Post.DoesNotExist:
            return HttpResponse("Tento článek neexistuje.", status=404)
        return await self.render_post(request, post, CommentForm())

    async def post(self, request, url_cze, *args, **kwargs):
        try:
            post = await Post.objects.select_related("author").aget(url_cze=url_cze)
        except Post.DoesNotExist:
            return HttpResponse("Tento článek neexistuje.", status=404)

        form = CommentForm(request.POST)
        if await sync_to_async(comment_rate_limited)(get_client_ip(request)):
            form.add_error(None, "Příliš mnoho pokusů o komentář. Zkuste to znovu za hodinu.")
            response = await self.render_post(request, post, form, status=429)
            response["Retry-After"] = "3600"
            return response

        if not form.is_valid():
            return await self.render_post(request, post, form, status=400)

        if turnstile_enabled():
            try:
                await verify_turnstile(request.POST.get("cf-turnstile-response", ""))
            except ValidationError as error:
                form.add_error(None, error)
                status = 503 if isinstance(error, TurnstileUnavailableError) else 400
                return await self.render_post(request, post, form, status=status)

        await Comment.objects.acreate(
            post=post,
            title=form.cleaned_data["comment_header"],
            nick=form.cleaned_data["comment_nick"],
            content=form.cleaned_data["comment_content"],
        )
        return redirect(request.path + "#komentare")


class IndexView(View):
    template_name = "index.html"

    async def get(self, request: HttpRequest, *args, **kwargs):
        queryset: QuerySet = (
            Post.objects.select_related("author")
            .annotate(Count("comments"))
            .order_by("-id")
        )
        all_tags_html = await get_all_html_tags()

        tag: None | Tag = None
        if "tag" in kwargs:
            try:
                tag = await Tag.objects.aget(url_cze=kwargs["tag"])
            except TagDoesNotExist:
                try:
                    tag = await Tag.objects.aget(url_eng=kwargs["tag"])
                except TagDoesNotExist:
                    assert tag is None
            if tag is not None:
                queryset = queryset.filter(tags=tag)

        if "search" in kwargs or "hledej" in kwargs:
            search_cze: str | None = kwargs.get("hledej")
            search_eng: str | None = kwargs.get("search")
            default_search = None
            search: str | None = search_cze or search_eng or default_search
            if search is not None:
                queryset = queryset.filter(
                    Q(content_cze__icontains=search) | Q(title_cze__icontains=search)
                )
        page_cze: int | None = kwargs.get("strana")
        page_eng: int | None = kwargs.get("page")
        default_page: int = 1
        current_page = page_cze or page_eng or default_page

        post_id_list = [id async for id in queryset.values_list("id", flat=True)]
        paginator = Paginator(post_id_list, settings.POSTS_ON_PAGE)
        page_obj = paginator.get_page(current_page)
        post_ids_on_current_page = page_obj.object_list
        queryset = queryset.filter(id__in=post_ids_on_current_page)
        posts = list[Post]()
        async for post in queryset.all():
            post.html_tags = await get_post_html_tags(post.tags)
            posts.append(post)

        return render(
            request,
            self.template_name,
            {"page_obj": page_obj, "posts": posts, "all_tags": all_tags_html},
        )

    async def post(self, request: HttpRequest, *args, **kwargs):
        searched_word = request.POST.get("search")
        return redirect(f"hledej/{searched_word}")


# GitHub webhooks authenticate by signature, without CSRF tokens.
@method_decorator(csrf_exempt, name="dispatch")
class DeployApiView(View):
    def post(self, request: HttpRequest, *args, **kwargs):
        if not hasattr(settings, "SECRET_GITHUB_KEY"):
            return HttpResponseServerError("Problem on server side!", status=501)
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        assert forwarded_for is not None
        req_ip_address = ip_address(forwarded_for)
        whitelist = httpx.get("https://api.github.com/meta").json()["hooks"]
        for valid_ip in whitelist:
            if req_ip_address in ip_network(valid_ip):
                break
        else:
            return HttpResponseForbidden("Bad IP address! Permission denied.")
        header_signature = request.META.get("HTTP_X_HUB_SIGNATURE_256")
        if header_signature is None:
            return HttpResponseForbidden("Bad signature! Permission denied.")
        sha_name, signature = header_signature.split("=")
        if sha_name != "sha256":
            return HttpResponseServerError("Operation not supported!", status=501)
        mac = hmac.new(
            force_bytes(settings.SECRET_GITHUB_KEY),
            msg=force_bytes(request.body),
            digestmod=sha256,
        )
        if not hmac.compare_digest(
            force_bytes(mac.hexdigest()), force_bytes(signature)
        ):
            return HttpResponseForbidden("Incorrect signature! Permission denied.")
        event = request.META.get("HTTP_X_GITHUB_EVENT", "ping")
        if event == "ping":
            return HttpResponse("pong")
        elif event == "push":
            request_body = json.loads(request.body)
            if "tags" in request_body["ref"]:
                commit_with_tag = request_body["after"]
                Popen(
                    f"poetry run python manage.py redeploy {commit_with_tag}",
                    shell=True,
                )
                return HttpResponse("redeploy called")
            else:
                return HttpResponse("Noticed, but it is not new tag to redeploy code.")
        return HttpResponse(status=204)


@staff_member_required
@require_POST
def upload_attachment(request):
    file = request.FILES.get("file")
    if file is None:
        return JsonResponse({"error": "No file."}, status=400)
    if file.size > UPLOAD_MAX_BYTES:
        return JsonResponse(
            {"error": f"Files must be {UPLOAD_MAX_BYTES // 2**20} MB or smaller."}, status=400
        )
    try:
        data, ext = prepare_upload(file.name, file.read())
    except PictureRefusedError as refused:
        return JsonResponse({"error": str(refused)}, status=400)
    day = timezone.localdate().strftime("%Y/%m/%d")
    path = default_storage.save(f"prose/{day}/{uuid4()}.{ext}", ContentFile(data))
    return JsonResponse({"url": default_storage.url(path)}, status=201)

