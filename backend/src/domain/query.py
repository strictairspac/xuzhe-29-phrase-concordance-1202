from .inputs import Cue


def query_parameters(cue: Cue) -> tuple[str, str]:
    terms = [word.lower() for word in cue.terms]
    phrase = terms[0]
    for distance, term in zip(cue.distances, terms[1:], strict=True):
        phrase += f" <{distance}> {term}"
    keywords = " & ".join(dict.fromkeys(terms))
    return keywords, phrase
