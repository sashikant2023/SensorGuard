from django.contrib.auth.decorators import login_required
from django.shortcuts import render

def home(request):
    return render(request, "core/home.html")

@login_required
def workspace(request):
    return render(request, "core/workspace.html")
