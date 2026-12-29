\version "2.26.0"
% House style for the generated .ly files (musicxml2ly output);
% each of them does \include "church_style.ily" after \version.

% true when the score's \header sets a subtitle or subsubtitle
#(define (has-subtitle? layout props)
   (chain-assoc-get 'header:subtitle props #f))
#(define (has-subsubtitle? layout props)
   (chain-assoc-get 'header:subsubtitle props #f))
#(define (has-composer? layout props)
   (chain-assoc-get 'header:composer props #f))
% true when the \header has titlecentered (set by tools/rebuild-score.py from
% title_centered = true under [score] in the score's NAME.toml)
#(define (title-centered? layout props)
   (chain-assoc-get 'header:titlecentered props #f))
#(define (subsubtitle-beside? layout props)
   (and (has-subsubtitle? layout props) (not (title-centered? layout props))))
#(define (subsubtitle-centered? layout props)
   (and (has-subsubtitle? layout props) (title-centered? layout props)))
% the subtitle's size: the \header's subtitlesize in pt (set by
% tools/rebuild-score.py from subtitle_size in the score's NAME.toml), else 12pt
#(define-markup-command (subtitle-size layout props arg) (markup?)
   (let* ((pt (chain-assoc-get 'header:subtitlesize props 12))
          (pt (if (string? pt) (string->number pt) pt)))
     (interpret-markup layout props
       (make-fontsize-markup (* 6 (/ (log (/ pt 11)) (log 2))) arg))))

% the score's own fonts, when its NAME.toml has score_fonts = true under
% [score]: tools/rebuild-score.py then writes the \header's titlefont and
% titlesize (a font name like "Arial Bold", and pt), and likewise for the
% subtitle and the composer, as MuseScore prints them. Without them, the
% house style below.
#(define (header-field props part key)
   (chain-assoc-get (string->symbol (string-append "header:" part key)) props #f))
#(define (score-font props part arg)
   (let* ((font (header-field props part "font"))
          (size (header-field props part "size"))
          (size (if (string? size) (string->number size) size)))
     (and font (make-override-markup (cons 'font-name font)
                 (if size (make-abs-fontsize-markup size arg) arg)))))
% the title: bold, at the \header's titlesize in pt (set by tools/rebuild-score.py
% from title_size in the score's NAME.toml), else font-size 4 (about 17.5pt)
#(define-markup-command (title-font layout props arg) (markup?)
   (let* ((pt (chain-assoc-get 'header:titlesize props #f))
          (pt (if (string? pt) (string->number pt) pt))
          (steps (if pt (* 6 (/ (log (/ pt 11)) (log 2))) 4)))
     (interpret-markup layout props
       (or (score-font props "title" arg) (make-fontsize-markup steps (make-bold-markup arg))))))
#(define-markup-command (subtitle-font layout props arg) (markup?)
   (interpret-markup layout props
     (or (score-font props "subtitle" arg) (make-subtitle-size-markup (make-bold-markup arg)))))
#(define-markup-command (composer-font layout props arg) (markup?)
   (interpret-markup layout props
     (or (score-font props "composer" arg)
         (make-override-markup '(font-name . "C059 Italic") arg))))

% a stressed syllable: underlined in red, the text itself stays black. The
% line is thick enough to see, and low enough (offset 6) to clear a "g" and
% not read as a melisma line. tools/rebuild-score.py writes
% \markup \stressed for lyric syllables underlined in MuseScore.
#(define-markup-command (stressed layout props arg) (markup?)
   (interpret-markup layout props
    #{ \markup \combine
         \with-color #red \override #'(thickness . 2) \override #'(offset . 6)
           \underline \transparent #arg
         #arg #}))

\paper {
  % Helvetica for all text (LilyPond 2.26 syntax; 2.24 used set-global-fonts)
  property-defaults.fonts.serif = "Helvetica"
  property-defaults.fonts.sans = "Helvetica"
  % first system starts at the margin like the others
  indent = 0
  % a score of a single system spans the width too (LilyPond's default for one
  % system is ragged-right, a short line); several systems are justified anyway
  ragged-right = ##f
  % no footer ("Music engraving by LilyPond ..." tagline)
  oddFooterMarkup = ##f
  evenFooterMarkup = ##f
  % with a subsubtitle (e.g. "toon N"): title on the left, subsubtitle on
  % the right, on one line; without one: title centered. With titlecentered
  % in the \header, the title stays centered and the subsubtitle
  % goes flush right on the same line. A subtitle (the
  % score's Subtitle text, see tools/rebuild-score.py) goes centered below
  % the title, in bold at 12pt (the title is about 17.5pt) or at the
  % \header's subtitlesize. A composer
  % (the score's Composer text) goes flush right below them, in a serif
  % italic: C059 (Century Schoolbook, with Cyrillic), which comes with
  % LilyPond. (With font-name set, \italic has no effect, hence "Italic"
  % in the name.) A score's own fonts (title-font etc. above) replace these.
  bookTitleMarkup = \markup \column {
    \if #subsubtitle-beside? \fill-line {
      \title-font \fromproperty #'header:title
      \fromproperty #'header:subsubtitle
    }
    \if #subsubtitle-centered? \overlay {
      \fill-line { \title-font \fromproperty #'header:title }
      \fill-line { \null \fromproperty #'header:subsubtitle }
    }
    \unless #has-subsubtitle? \fill-line {
      \title-font \fromproperty #'header:title
    }
    \if #has-subtitle? \column {
      \vspace #0.3
      \fill-line {
        \subtitle-font \fromproperty #'header:subtitle
      }
      \vspace #0.8
    }
    \if #has-composer? \column {
      \vspace #0.3
      \fill-line { \null \composer-font \fromproperty #'header:composer }
      \vspace #0.5
    }
  }
}

% Engraver for the Score context: drops the verse numbers if they are all
% "1.", i.e. if the score has a single verse.
#(define (only-several-stanza-numbers context)
   (let ((numbers '()))
     (make-engraver
      (acknowledgers
       ((stanza-number-interface engraver grob source-engraver)
        (set! numbers (cons grob numbers))))
      ((finalize engraver)
       (if (every (lambda (g) (equal? (ly:grob-property g 'text) "1.")) numbers)
           (for-each ly:grob-suicide! numbers))))))

\layout {
  \context {
    % no staff names ("Women"/"Men" set by musicxml2ly)
    \Staff
    \remove "Instrument_name_engraver"
  }
  \context {
    % nor the name of a part of two staves, which musicxml2ly sets on its
    % PianoStaff ("Koor" in alleluia_begrafenis, prokimen_begrafenis)
    \PianoStaff
    \remove "Instrument_name_engraver"
  }
  \context {
    % verse numbers ("1.", "2.", ... set by musicxml2ly) only when there
    % is more than one verse
    \Score
    \consists #only-several-stanza-numbers
    % text at a barline (repeat counts like "3×" from \textEndMark) at
    % the lyrics' size; LilyPond's default is smaller
    \override TextMark.font-size = #(* 6 (/ (log (/ 14 11)) (log 2)))
  }
  \context {
    \Lyrics
    % 14pt: text is 11pt at the default staff size 20, and each
    % font-size step scales by 2^(1/6)
    \override LyricText.font-size = #(* 6 (/ (log (/ 14 11)) (log 2)))
    % more room between syllables and around hyphens for the larger text
    % (with 2.26 this needed 1.4 while the Heer ik roep tones ended with a
    % measure alone; since the densest odd measure stands alone, 1.6 fits)
    \override LyricSpace.minimum-distance = #1.6
    \override LyricHyphen.minimum-distance = #1.6
  }
}
