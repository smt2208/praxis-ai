// A single responsive illustration. The sky and ridge colors follow the active theme.
const pines = [
  [5, 423, 1.85], [47, 420, 1.02], [77, 423, 1.48], [109, 430, .83],
  [151, 428, 1.14], [174, 436, .65], [206, 440, .96], [246, 445, .64],
  [269, 448, .4], [303, 448, .58], [342, 454, .32], [370, 455, .44],
  [1268, 450, .44], [1300, 428, .54], [1329, 425, .75], [1353, 415, .53],
  [1395, 406, .81], [1432, 408, 1.16], [1452, 408, .73], [1480, 396, .9],
  [1523, 392, 1.42], [1567, 385, 1.06], [1593, 381, 1.76],
];

export function Landscape() {
  return (
    <svg className="landscape" aria-hidden="true" viewBox="0 0 1600 460" preserveAspectRatio="none">
      <defs>
        <linearGradient id="lake" x2="0" y2="1">
          <stop stopColor="var(--horizon)" />
          <stop offset="1" stopColor="var(--water)" />
        </linearGradient>
        <radialGradient id="halo">
          <stop stopColor="var(--sun)" stopOpacity=".8" />
          <stop offset="1" stopColor="var(--sun)" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="mountains" x2="0" y2="1">
          <stop stopColor="var(--far)" />
          <stop offset="1" stopColor="var(--horizon)" />
        </linearGradient>
        <path id="pine" d="M-2 2v-20l-20 4 13-16-10 2 12-17-9 2 10-16-6 1 9-17-4 2 7-27 7 27-4-2 9 17-6-1 10 16-9-2 12 17-10-2 13 16-20-4V2Z" />
        <path id="bird" d="M0 0q8-2 14 4Q20-4 31-4 21-2 14 8 10 3 0 0" />
      </defs>

      <circle cx="1216" cy="198" r="218" fill="url(#halo)" />
      <circle cx="1216" cy="198" r="59" fill="var(--sun)" />
      <g fill="var(--near)" opacity=".78">
        <use href="#bird" transform="translate(316 128) rotate(9)" />
        <use href="#bird" transform="translate(358 102) scale(.63)" />
        <use href="#bird" transform="translate(376 138) scale(.45)" />
      </g>

      {/* Distant peaks and sunlit faces */}
      <path fill="url(#mountains)" d="M0 82 93 134 131 119 180 154 206 162 248 198 290 192 358 228 431 196 460 207 477 205 536 252 565 240 625 264 649 260 713 292 757 284 813 301 903 252 937 263 993 220 1036 205 1060 182 1099 215 1131 219 1174 254 1270 210 1307 195 1380 120 1408 139 1446 114 1501 151 1600 88V355H0Z" />
      <path fill="var(--horizon)" opacity=".66" d="m131 119 49 35 26 8 42 36-53-20-14 3-15-18-10 1zM358 228l73-32 29 11 17-2 59 47-53-24-23 2-25-21zM993 220l43-15 24-23-16 37-17 1-42 37 27-38zM1270 210l37-15 73-75-24 47-5 23-12-10-25 27zM1408 139l38-25-54 89 14-44-30 23z" />
      <path fill="var(--middle)" d="M0 120 40 143 75 139 126 179 192 213 231 217 277 244 339 252 381 276 478 254 513 273 566 280 623 307 668 296 727 318 855 316 972 275 991 275 1024 260 1051 264 1119 244 1159 263 1234 264 1351 214 1398 209 1490 159 1600 127V354H0Z" />
      <path fill="var(--ridge)" d="M0 203 106 232 195 266 262 257 298 269 368 280 412 298 461 291 511 312 611 326 699 350H0ZM925 350l76-35 57-8 52-20 73 8 99-33 79-5 70-37 75-18 94-41v189Z" />

      {/* The lake */}
      <path fill="url(#lake)" d="M0 348h1600v112H0Z" />
      <path fill="var(--sun)" opacity=".65" d="m455 367 330-2 27 2-179 2zm246 30 190-4 49 2-126 3zm73 21 366-4-181 6zm-384 17 223-5 110 3-182 3zm272-53 253-3 162 2-236 2zm279-26 228-3-74 4zm-83 88 237-5 24 3-120 3z" />
      <path fill="var(--near)" d="M0 193q101 39 166 97l78 7 70 22 77 6 78 27 107 10-83 4-118-4-125 14H0ZM1600 179l-110 70-77 27-56 36-131 10-123 39 93-2 138 23h266Z" />

      {/* Observatory on the eastern shore */}
      <g fill="var(--shore)">
        <path d="M1231 376v-56h69v56zM1226 316a39.5 39.5 0 0 1 79 0Z" />
        <path d="m1254 287-37-28 8-11 38 32zm-41-29 11-15 6 4-11 15zM1228 371v-28h-34v33z" />
        <path fill="#ffe1a2" d="M1244 333h5v10h-5zm14 0h5v10h-5zm14 0h5v10h-5zm14 0h5v10h-5zm-82 19h10v7h-10z" />
        <path stroke="var(--middle)" fill="none" d="M1283 315q-2-30-21-38" strokeWidth="3" />
      </g>
      <g fill="var(--shore)">
        <path d="M0 320q77 22 135 59t145 27l51 15 102 6 88 22 147 11H0ZM1600 269l-96 50-96 26-102 22-72-3-54 12-28 18-87 17-47 17-111 19-178 13h871Z" />
        {pines.map(([x, y, scale]) => (
          <use key={x} href="#pine" transform={`translate(${x} ${y}) scale(${scale})`} />
        ))}
      </g>
    </svg>
  );
}
