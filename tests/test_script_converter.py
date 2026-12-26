"""Simplified to Traditional, word by word (TASK-1376)."""

import pytest

from services.vocabulary_ladder.script_converter import ScriptConverter, sense_forms

pytest.importorskip('opencc')


@pytest.fixture(scope='module')
def conv():
    return ScriptConverter()


@pytest.mark.parametrize('simplified,traditional', [
    # OpenCC on the whole sentence joined characters of two words here
    ('爱迪生发明了电灯', '愛迪生發明了電燈'),
    ('人们在码头迎接出征的士兵。', '人們在碼頭迎接出征的士兵。'),
    ('这台风扇很吵', '這臺風扇很吵'),
    ('他认真地看表演', '他認真地看表演'),
    # one-character words that depend on their neighbours
    ('两只鸟只吃虫', '兩隻鳥只吃蟲'),
    ('衣服很快就干了', '衣服很快就乾了'), ('他干了十年', '他幹了十年'),
    ('冲洗头发后吹干', '沖洗頭髮後吹乾'),
    ('一碗面有名气', '一碗麵有名氣'), ('这面旗子', '這面旗子'),
    ('她签合同', '她簽合同'), ('求了一个好签', '求了一個好籤'),
    ('姐姐不准我进', '姐姐不准我進'), ('田地里长不出庄稼', '田地裡長不出莊稼'),
    # an everyday word is not swapped for a computing term
    ('他打开门', '他打開門'), ('血液循环', '血液循環'), ('骏马奔驰', '駿馬奔馳'),
    ('食品添加剂', '食品添加劑'), ('谢谢你的支持', '謝謝你的支持'),
    # words Taiwan calls something else still change
    ('软件和信息', '軟體和資訊'),
])
def test_sentences(conv, simplified, traditional):
    assert conv.convert(simplified) == traditional


def test_headword_takes_the_form_of_its_meaning(conv):
    dry, do = 131448, 11413
    assert conv.convert('干', dry) == '乾' and conv.convert('干', do) == '幹'
    assert conv.convert_content({'options': ['干', '湿']}, dry) == {'options': ['乾', '溼']}
    assert conv.convert('请把这张表交给办公室', 85964) == '請把這張表交給辦公室'
    assert conv.convert('他买了一块表。', 85964) == '他買了一塊錶。'


def test_sense_file_loads():
    assert len(sense_forms()) == 8
    assert all(len(s) == len(t) == 1 for s, t in sense_forms().values())


def test_text_without_hanzi_passes_through(conv):
    assert conv.convert('gān (gan1)') == 'gān (gan1)'
    assert conv.convert(None) is None


def test_curated_override_wins():
    assert ScriptConverter({'发明': '〔X〕'}).convert('他发明了灯') == '他〔X〕了燈'
