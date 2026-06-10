from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Q
from .models import Post, Comment, Follow, Like, Profile, Notification


# ─── Auth ───────────────────────────────────────────────────────────────────

def register_view(request):
    if request.user.is_authenticated:
        return redirect('home')
    if request.method == 'POST':
        print("POST DATA:", request.POST)
        print("USERNAME:", request.POST.get('username'))
        username = request.POST['username'].strip()
        email = request.POST['email'].strip()
        password = request.POST['password']
        password2 = request.POST['password2']
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()

        if password != password2:
            messages.error(request, 'Passwords do not match.')
        elif len(password) < 6:
            messages.error(request, 'Password must be at least 6 characters.')
        elif User.objects.filter(username=username).exists():
            messages.error(request, 'Username already taken.')
        elif User.objects.filter(email=email).exists():
            messages.error(request, 'Email already registered.')
        else:
            user = User.objects.create_user(
                username=username, email=email, password=password,
                first_name=first_name, last_name=last_name
            )
            login(request, user)
            messages.success(request, f'Welcome to SocialConnect, {username}!')
            return redirect('home')
    return render(request, 'register.html')


def login_view(request):
    if request.user.is_authenticated:
        return redirect('home')
    if request.method == 'POST':
        username = request.POST['username'].strip()
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect(request.POST.get('next', 'home'))
        else:
            messages.error(request, 'Invalid username or password.')
    return render(request, 'login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


# ─── Feed ────────────────────────────────────────────────────────────────────

@login_required
def home(request):
    following_ids = Follow.objects.filter(follower=request.user).values_list('following_id', flat=True)
    posts = Post.objects.filter(
        Q(author=request.user) | Q(author_id__in=following_ids)
    ).select_related('author', 'author__profile').prefetch_related('likes', 'comments')

    suggested = User.objects.exclude(id=request.user.id).exclude(
        id__in=following_ids
    ).select_related('profile')[:5]

    unread_count = Notification.objects.filter(recipient=request.user, is_read=False).count()

    return render(request, 'home.html', {
        'posts': posts,
        'suggested': suggested,
        'unread_count': unread_count,
    })


@login_required
def explore(request):
    q = request.GET.get('q', '').strip()
    if q:
        posts = Post.objects.filter(content__icontains=q).select_related('author', 'author__profile')
        users = User.objects.filter(
            Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
        ).select_related('profile').exclude(id=request.user.id)
    else:
        posts = Post.objects.all().select_related('author', 'author__profile')
        users = User.objects.exclude(id=request.user.id).select_related('profile')[:10]
    return render(request, 'explore.html', {'posts': posts, 'users': users, 'q': q})


# ─── Posts ───────────────────────────────────────────────────────────────────

@login_required
def create_post(request):
    if request.method == 'POST':
        content = request.POST.get('content', '').strip()
        if content:
            Post.objects.create(
                author=request.user,
                content=content,
                image=request.FILES.get('image')
            )
    return redirect('home')


@login_required
def delete_post(request, post_id):
    post = get_object_or_404(Post, id=post_id, author=request.user)
    if request.method == 'POST':
        post.delete()
    return redirect('home')


@login_required
def like_post(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    like, created = Like.objects.get_or_create(user=request.user, post=post)
    if not created:
        like.delete()
    else:
        if post.author != request.user:
            Notification.objects.create(
                recipient=post.author, sender=request.user,
                notif_type='like', post=post
            )
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'likes': post.likes_count(), 'liked': created})
    return redirect(request.META.get('HTTP_REFERER', 'home'))


@login_required
def add_comment(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    if request.method == 'POST':
        text = request.POST.get('text', '').strip()
        if text:
            Comment.objects.create(post=post, author=request.user, text=text)
            if post.author != request.user:
                Notification.objects.create(
                    recipient=post.author, sender=request.user,
                    notif_type='comment', post=post
                )
    return redirect(request.META.get('HTTP_REFERER', 'home'))


@login_required
def delete_comment(request, comment_id):
    comment = get_object_or_404(Comment, id=comment_id, author=request.user)
    if request.method == 'POST':
        comment.delete()
    return redirect(request.META.get('HTTP_REFERER', 'home'))


# ─── Follow ───────────────────────────────────────────────────────────────────

@login_required
def follow_toggle(request, username):
    target = get_object_or_404(User, username=username)
    if target == request.user:
        return redirect('profile', username=username)
    follow, created = Follow.objects.get_or_create(follower=request.user, following=target)
    if not created:
        follow.delete()
    else:
        Notification.objects.create(
            recipient=target, sender=request.user, notif_type='follow'
        )
    return redirect(request.META.get('HTTP_REFERER', 'home'))


# ─── Profile ─────────────────────────────────────────────────────────────────

@login_required
def profile_view(request, username):
    profile_user = get_object_or_404(User, username=username)
    profile, _ = Profile.objects.get_or_create(user=profile_user)
    posts = Post.objects.filter(author=profile_user).select_related('author').prefetch_related('likes', 'comments')
    is_following = Follow.objects.filter(follower=request.user, following=profile_user).exists()
    followers = Follow.objects.filter(following=profile_user).select_related('follower')
    following = Follow.objects.filter(follower=profile_user).select_related('following')

    return render(request, 'profile.html', {
        'profile_user': profile_user,
        'profile': profile,
        'posts': posts,
        'is_following': is_following,
        'followers': followers,
        'following': following,
    })


@login_required
def update_profile(request):
    if request.method == 'POST':
        user = request.user
        profile = user.profile
        user.first_name = request.POST.get('first_name', '').strip()
        user.last_name = request.POST.get('last_name', '').strip()
        user.email = request.POST.get('email', '').strip()
        user.save()
        profile.bio = request.POST.get('bio', '').strip()
        profile.location = request.POST.get('location', '').strip()
        profile.website = request.POST.get('website', '').strip()
        if 'profile_pic' in request.FILES:
            profile.profile_pic = request.FILES['profile_pic']
        profile.save()
        messages.success(request, 'Profile updated!')
    return redirect('profile', username=request.user.username)


# ─── Notifications ────────────────────────────────────────────────────────────

@login_required
def notifications(request):
    notifs = Notification.objects.filter(recipient=request.user).select_related('sender', 'post')
    notifs.filter(is_read=False).update(is_read=True)
    return render(request, 'notifications.html', {'notifs': notifs})
