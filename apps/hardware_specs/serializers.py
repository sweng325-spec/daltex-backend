from rest_framework import serializers
from .models import BaseAsset, ComputerAsset, PrinterAsset, TabletAsset, MonitorAsset
from .models import (
    BaseAsset,
    ComputerAsset,
    PrinterAsset,
    TabletAsset,
    MonitorAsset,
    NetworkDeviceAsset,
)

# 1️⃣ الـ Serializers الخاصة بالموديلات المورثة (Polymorphic Specs)
class ComputerSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name_en', read_only=True)

    class Meta:
        model = ComputerAsset
        fields = [
            'asset_code',
            'brand',
            'model_or_pn',
            'serial_number',
            'description',
            'category_name',

            # Computer Specifications
            'pc_type',
            'processor',
            'memory_ram',
            'hard_disk',
            'gpu',

            # Peripherals Saved in asset_computers
            'monitor_brand',
            'monitor_model',
            'monitor_inches',
            'monitor_serial',
            'keyboard_brand',
            'keyboard_model',
            'keyboard_serial',
            'mouse_brand',
            'mouse_model',
            'mouse_serial',
            'bag_brand',
            'bag_model_or_description',
            'accessories_others',
        ]

    def to_internal_value(self, data):
        if isinstance(data, dict) and 'pc_type' in data and isinstance(data['pc_type'], str):
            val = data['pc_type'].strip().lower()
            if val:
                data = {**data, 'pc_type': val}
        return super().to_internal_value(data)

class PrinterSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrinterAsset
        fields = '__all__'


class TabletSerializer(serializers.ModelSerializer):
    class Meta:
        model = TabletAsset
        fields = '__all__'


class MonitorSerializer(serializers.ModelSerializer):
    class Meta:
        model = MonitorAsset
        fields = '__all__'


# 2️⃣ الـ Serializer الرئيسي للأصل الأساسي
class BaseAssetSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name_en', read_only=True)

    class Meta:
        model = BaseAsset
        fields = '__all__'

    def validate_serial_number(self, value):
        """Ensure serial number is unique and stored uppercase."""
        normalized = value.strip().upper()

        instance_code = self.instance.asset_code if self.instance else None
        if BaseAsset.objects.filter(serial_number=normalized).exclude(asset_code=instance_code).exists():
            raise serializers.ValidationError("A device with this serial number already exists.")
        return normalized


# 3️⃣ الـ Serializer المجمع والمسطح لعرض الجدول بالكامل في الـ React
class BaseAssetFlatSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name_en', read_only=True)
    current_custody = serializers.SerializerMethodField()
    specs = serializers.SerializerMethodField()

    class Meta:
        model = BaseAsset
        fields = [
            'asset_code', 'serial_number', 'brand', 'model_or_pn', 'status',
            'description', 'category_name', 'current_custody', 'specs'
        ]

    def get_current_custody(self, obj):
        """
        جلب بيانات العهدة النشطة الحالية فقط وسحب بيانات الموظف
        وموقعه الجغرافي من خلال الـ branch_structure الجديد بأمان.
        """
        latest_custody = obj.custody_history.filter(
            action_type='issue',
            return_date__isnull=True
        ).order_by('-assignment_date', '-id').first()

        if latest_custody and latest_custody.employee:
            emp = latest_custody.employee

            # 🌟 الغوص الذكي والأمن عبر الهيكل الإداري الجديد الموحد
            branch_name = None
            sector_name = None
            department_name = None

            if emp.branch_structure:
                struct = emp.branch_structure
                # جلب اسم الفرع (مع fallback لـ name_an التابع لجدول الفروع لديك)
                if struct.branch:
                    branch_name = getattr(struct.branch, 'name_an', None) or getattr(struct.branch, 'name', None) or str(struct.branch)

                # جلب اسم القطاع
                if struct.sector:
                    sector_name = getattr(struct.sector, 'name', None) or str(struct.sector)

                # جلب اسم الإدارة
                if struct.department:
                    department_name = getattr(struct.department, 'name', None) or str(struct.department)

            return {
                "employee_code": emp.employee_code,
                "employee_name_ar": emp.name_ar,
                "employee_name_en": emp.name_en,
                "employee_email": emp.email,  # إرجاع الإيميل الجديد أيضاً للفرونت إند
                "branch_name": branch_name,
                "sector_name": sector_name,
                "department_name": department_name,
                "assignment_date": latest_custody.assignment_date
            }
        return None

    def get_specs(self, obj):
        """تحديد نوع الموديل المورث ديناميكياً وإرجاع مواصفاته التقنية الخاصة"""
        if hasattr(obj, 'computerasset'):
            return ComputerSerializer(obj.computerasset).data
        elif hasattr(obj, 'printerasset'):
            return PrinterSerializer(obj.printerasset).data
        elif hasattr(obj, 'tabletasset'):
            return TabletSerializer(obj.tabletasset).data
        elif hasattr(obj, 'monitorasset'):
            return MonitorSerializer(obj.monitorasset).data
        elif hasattr(obj, 'networkdeviceasset'):
            return NetworkDeviceSerializer(obj.networkdeviceasset).data
        return None
    
class NetworkDeviceSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name_en', read_only=True)

    class Meta:
        model = NetworkDeviceAsset
        fields = '__all__'