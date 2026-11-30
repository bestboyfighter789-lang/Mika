from django.contrib import admin

from .models import Discipline, EmailOTP, Membership, Project


@admin.register(Discipline)
class DisciplineAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'color', 'position')
    list_editable = ('color', 'position')
    prepopulated_fields = {'slug': ('name',)}


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    autocomplete_fields = ('user',)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'invite_code', 'member_count', 'created_at')
    search_fields = ('name', 'invite_code', 'owner__username')
    list_filter = ('created_at',)
    readonly_fields = ('invite_code', 'created_at')
    inlines = [MembershipInline]

    def save_related(self, request, form, formsets, change):
        """Every project must have its owner as a member.

        `get_project()` filters on `Membership`, not `Project.owner`, so a
        project created here without an inline row would 404 for its own owner.
        Runs after inlines are saved so `unique_project_member` can't collide.
        """
        super().save_related(request, form, formsets, change)
        obj = form.instance
        if obj.owner_id is None:
            return
        Membership.objects.update_or_create(
            project=obj,
            user_id=obj.owner_id,
            defaults={'role': Membership.ROLE_OWNER},
        )
        # Keep exactly one owner: demote any other member flagged as owner.
        Membership.objects.filter(
            project=obj, role=Membership.ROLE_OWNER
        ).exclude(user_id=obj.owner_id).update(role=Membership.ROLE_MEMBER)


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'project', 'role', 'joined_at')
    list_filter = ('role',)
    search_fields = ('user__username', 'project__name')


@admin.register(EmailOTP)
class EmailOTPAdmin(admin.ModelAdmin):
    """Read-only: a demo of what verification looks like behind the scenes."""

    list_display = (
        'user',
        'purpose',
        'created_at',
        'expires_at',
        'attempts',
        'is_used',
    )
    list_filter = ('purpose', 'consumed_at')
    search_fields = ('user__username', 'user__email')
    readonly_fields = (
        'user',
        'code_hash',
        'purpose',
        'created_at',
        'expires_at',
        'attempts',
        'consumed_at',
    )

    @admin.display(boolean=True, description='Used')
    def is_used(self, obj):
        return obj.consumed_at is not None

    def has_add_permission(self, request):
        return False
