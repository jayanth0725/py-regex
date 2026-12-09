from dataclasses import dataclass
from enum import Enum, auto


class TokenKind(Enum):
    LITERAL = auto()
    OPERATOR = auto()
    EPSILON = auto()


@dataclass(frozen=True)
class Token:
    kind: TokenKind
    value: str = ""


EPSILON_TOKEN = Token(TokenKind.EPSILON)
OPERATOR_CHARS = set("+*|.()+?[]")


def tokenise_regex(regex_str):
    tokens = []
    i = 0
    length = len(regex_str)
    in_char_class = False

    while i < length:
        if regex_str[i] == '\\' and i + 1 < length:
            # Group the backslash and the escaped character as one literal token
            tokens.append(Token(TokenKind.LITERAL, regex_str[i+1]))
            i += 2
        else:
            char = regex_str[i]
            if in_char_class:
                if char == ']':
                    in_char_class = False
                    tokens.append(Token(TokenKind.OPERATOR, char))
                elif char == '-':
                    tokens.append(Token(TokenKind.OPERATOR, char))
                else:
                    tokens.append(Token(TokenKind.LITERAL, char))
            else:
                if char == '[':
                    in_char_class = True
                    tokens.append(Token(TokenKind.OPERATOR, char))
                elif char in OPERATOR_CHARS:
                    tokens.append(Token(TokenKind.OPERATOR, char))
                else:
                    tokens.append(Token(TokenKind.LITERAL, char))
            i += 1

    return tokens


def is_operand(token):
    return token.kind in (TokenKind.LITERAL, TokenKind.EPSILON)


def is_malformed(tokens):
    if not tokens:
        return False

    # Check for stacked quantifiers
    quantifiers = {
        Token(TokenKind.OPERATOR, "*"),
        Token(TokenKind.OPERATOR, "+"),
        Token(TokenKind.OPERATOR, "?"),
    }
    union_op = Token(TokenKind.OPERATOR, "|")
    lparen_op = Token(TokenKind.OPERATOR, "(")
    rparen_op = Token(TokenKind.OPERATOR, ")")
    lbracket_op = Token(TokenKind.OPERATOR, "[")
    rbracket_op = Token(TokenKind.OPERATOR, "]")

    for i in range(len(tokens) - 1):
        if tokens[i] in quantifiers and tokens[i+1] in quantifiers:
            return True

        # Check for empty or missing operands with '|'
        if tokens[i] == union_op and tokens[i+1] == union_op:
            return True

    # Check if the tokens starts or ends without an operand before an operator
    if tokens[0] in (quantifiers | {union_op}):
        return True
    if tokens[-1] == union_op:
        return True

    # Check for unbalanced paranthesis/brackets
    if tokens.count(lparen_op) != tokens.count(rparen_op):
        return True
    if tokens.count(lbracket_op) != tokens.count(rbracket_op):
        return True

    # Validate character classes (non-empty and valid ranges)
    dash_op = Token(TokenKind.OPERATOR, "-")
    i = 0
    while i < len(tokens):
        if tokens[i] == lbracket_op:
            i += 1
            class_chars = []
            while i < len(tokens) and tokens[i] != rbracket_op:
                class_chars.append(tokens[i])
                i += 1

            if i >= len(tokens) or not class_chars:
                return True

            j = 0
            while j < len(class_chars):
                if j + 2 < len(class_chars) and class_chars[j + 1] == dash_op:
                    if ord(class_chars[j].value) > ord(class_chars[j + 2].value):
                        return True
                    j += 3
                else:
                    j += 1
        i += 1

    return False


def preprocess_character_classes(tokens):
    result = []
    i = 0
    length = len(tokens)

    lbracket_op = Token(TokenKind.OPERATOR, '[')
    rbracket_op = Token(TokenKind.OPERATOR, ']')
    dash_op = Token(TokenKind.OPERATOR, '-')
    lparen_op = Token(TokenKind.OPERATOR, '(')
    rparen_op = Token(TokenKind.OPERATOR, ')')
    union_op = Token(TokenKind.OPERATOR, '|')

    while i < length:
        if tokens[i] == lbracket_op:
            i += 1  # Move past '['
            class_chars = []

            # Collect everything inside the brackets
            while i < length and tokens[i] != rbracket_op:
                class_chars.append(tokens[i])
                i += 1

            if not class_chars:
                raise ValueError("Empty character class")

            # Expand ranges ([a-z]) and individual characters ([abc])
            expanded = []
            j = 0
            while j < len(class_chars):
                # Check if it is a character range like [a-z]
                if j + 2 < len(class_chars) and class_chars[j+1] == dash_op:
                    start_char = ord(class_chars[j].value)
                    end_char = ord(class_chars[j+2].value)
                    if start_char > end_char:
                        raise ValueError(f"Invalid character range: {class_chars[j].value}-{class_chars[j+2].value}")

                    for ascii_val in range(start_char, end_char + 1):
                        expanded.append(Token(TokenKind.LITERAL, chr(ascii_val)))
                    j += 3  # Skip the 'a', '-' and 'z'
                else:
                    # It is a character class like [abc]
                    expanded.append(Token(TokenKind.LITERAL, class_chars[j].value))
                    j += 1

            # Join them with or operator and wrap in parentheses
            # So [abc] becomes (a|b|c)
            result.append(lparen_op)
            for idx, char in enumerate(expanded):
                result.append(char)
                if idx < len(expanded) - 1:
                    result.append(union_op)
            result.append(rparen_op)
        else:
            # Not part of a character class, just append the character normally
            result.append(tokens[i])

        i += 1

    return result


def add_concatenation(tokens):
    parsed = []
    length = len(tokens)

    # Characters that can appear on the left side of a concatenation
    left_set = {Token(TokenKind.OPERATOR, ch) for ch in ")*+?"}
    # Characters that can appear on the right side of a concatenation
    right_set = {Token(TokenKind.OPERATOR, ch) for ch in "(["}
    concat_op = Token(TokenKind.OPERATOR, '.')

    for i in range(length):
        parsed.append(tokens[i])

        # Ensures the checks stay within the string
        if i + 1 < length:
            char1 = tokens[i]
            char2 = tokens[i+1]

            # A '.' is needed if: (Left is alnum or in left_set) and (Right in alnum or in right_set)
            if (is_operand(char1) or char1 in left_set) and (is_operand(char2) or char2 in right_set):
                parsed.append(concat_op)

    return parsed


def precedence(op):
    if op.kind != TokenKind.OPERATOR:
        return 0
    match op.value:
        case '|':
            return 1
        case '.':
            return 2
        case '*' | '+' | '?':
            return 3
    return 0


def postfix_conversion(tokens):
    postfix = []
    stack = []
    lparen_op = Token(TokenKind.OPERATOR, '(')
    rparen_op = Token(TokenKind.OPERATOR, ')')

    for char in tokens:
        if is_operand(char):
            postfix.append(char)
        elif char == lparen_op:
            stack.append(char)
        elif char == rparen_op:
            while stack and stack[-1] != lparen_op:
                postfix.append(stack.pop())
            if stack:
                stack.pop() # Remove the '('
        else:   # It's an operator: |, ., *, +, or ?
            while stack and stack[-1] != lparen_op and precedence(char) <= precedence(stack[-1]):
                postfix.append(stack.pop())
            stack.append(char)

    # Pop any remaing operators off the stack
    while stack:
        postfix.append(stack.pop())

    return postfix


def desugar_postfix(postfix):
    stack = []
    concat_op = Token(TokenKind.OPERATOR, '.')
    union_op = Token(TokenKind.OPERATOR, '|')
    star_op = Token(TokenKind.OPERATOR, '*')

    for token in postfix:
        if token.kind == TokenKind.OPERATOR:
            match token.value:
                case '.':
                    # Concatenation pops two operands
                    right = stack.pop()
                    left = stack.pop()
                    stack.append(left + right + [concat_op])

                case '|':
                    # Union pops two operands
                    right = stack.pop()
                    left = stack.pop()
                    stack.append(left + right + [union_op])

                case '*':
                    # Kleene star pops one operands
                    operand = stack.pop()
                    stack.append(operand + [star_op])

                case '+':
                    # + pops one operand (A) and pushes AA*
                    operand = stack.pop()
                    stack.append(operand + operand + [star_op, concat_op])

                case '?':
                    # ? pops one operand (A) and pushes A|ε
                    operand = stack.pop()
                    stack.append(operand + [EPSILON_TOKEN, union_op])

                case _:
                    stack.append([token])
        else:
            # It's an operand. Push it to the stack as a list to concatenate later.
            stack.append([token])

    # If the regex is valid, the stack will contain exactly one string at the end
    return stack[0] if stack else []
