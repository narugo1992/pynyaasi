import pytest

from pynyaasi.nyaasi import CategoryType
from pynyaasi.sukebei import CategoryType as SukebeiCategory
from pynyaasi.utils import load_from_enum, load_text_from_enum


@pytest.mark.unittest
class TestUtilsEnum:
    def test_load_from_enum(self):
        assert load_from_enum('1_4', CategoryType) is CategoryType.ANIME_RAW
        assert load_from_enum('1_4', SukebeiCategory) is SukebeiCategory.ART_MANGA
        assert load_from_enum('0_0', CategoryType) is CategoryType.ALL_CATEGORIES
        assert load_from_enum(CategoryType.ANIME_RAW, CategoryType) is CategoryType.ANIME_RAW

        with pytest.raises(ValueError):
            _ = load_from_enum('xxx', CategoryType)
        with pytest.raises(TypeError):
            _ = load_from_enum(123, CategoryType)

    def test_load_text_from_enum(self):
        assert load_text_from_enum(CategoryType.ALL_CATEGORIES, CategoryType) == '0_0'
        assert load_text_from_enum(CategoryType.ANIME_RAW, CategoryType) == '1_4'

        assert load_text_from_enum('0_0', CategoryType) == '0_0'
        assert load_text_from_enum('1_4', CategoryType) == '1_4'

        with pytest.raises(TypeError):
            _ = load_text_from_enum(1, CategoryType)

    @pytest.mark.parametrize('load', [load_from_enum, load_text_from_enum])
    def test_reject_other_enum_with_same_value(self, load):
        with pytest.raises(TypeError):
            load(SukebeiCategory.ART_MANGA, CategoryType)
