from django.template import Library

register = Library()


@register.filter
def rm_pg_nr(path: str):
    return "/".join(list(filter(None, path.split("/")))[:-1])
