from django.contrib import admin
from .models import Branch, Sector, Department, BranchStructure, SubDepartment


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = (
        'branch_id',
        'branch_code',
        'name_en',
        'name_ar',
        'location',
        'sub_location',
        'created_at',
    )
    search_fields = ('branch_code', 'name_en', 'name_ar', 'location')
    ordering = ('branch_id',)


@admin.register(Sector)
class SectorAdmin(admin.ModelAdmin):
    list_display = ('sector_id', 'sector_name')
    search_fields = ('sector_name',)
    ordering = ('sector_id',)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('id', 'name')
    search_fields = ('name',)
    ordering = ('id',)


@admin.register(BranchStructure)
class BranchStructureAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'get_branch',
        'get_sector',
        'get_department',
        'created_at',
    )
    list_filter = ('branch', 'sector', 'department')
    search_fields = (
        'branch__name_en',
        'branch__name_ar',
        'branch__branch_code',
        'sector__sector_name',
        'department__name',
    )
    raw_id_fields = ('branch', 'sector', 'department')
    ordering = ('id',)

    @admin.display(description='Branch')
    def get_branch(self, obj):
        return obj.branch.name_en or obj.branch.name_ar or str(obj.branch)

    @admin.display(description='Sector')
    def get_sector(self, obj):
        return obj.sector.sector_name if obj.sector else "—"

    @admin.display(description='Department')
    def get_department(self, obj):
        return obj.department.name if obj.department else "—"


@admin.register(SubDepartment)
class SubDepartmentAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'name',
        'name_en',
        'branch_structure',
        'created_at',
    )
    list_filter = ('branch_structure__branch', 'branch_structure__sector')
    search_fields = ('name', 'name_en', 'branch_structure__branch__name_en')
    raw_id_fields = ('branch_structure',)
    ordering = ('id',)