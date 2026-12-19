from django import forms


class AnswerForm(forms.Form):
    answer_text = forms.CharField(label="Ответ", max_length=100)
